"""The administrator's Storage page and the numbers behind it."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.models import Game, GameSong, Song, User
from app.services.storage import human_size, percent, storage_report
from tests.conftest import add_user, create_game, login, seed_songs


def test_human_size():
    assert human_size(0) == "0 bytes"
    assert human_size(1) == "1 byte"
    assert human_size(999) == "999 bytes"
    assert human_size(1500) == "1.50 KB"
    assert human_size(4_200_000) == "4.20 MB"
    assert human_size(42_000_000) == "42.0 MB"
    assert human_size(420_000_000) == "420 MB"
    assert human_size(1_350_000_000) == "1.35 GB"
    assert percent(1, 0) == 0.0 and percent(1, 4) == 25.0


def _setup(tmp_path: Path, engine):
    tmp_path.mkdir(exist_ok=True)
    clips = tmp_path / "clips"
    clips.mkdir()
    (tmp_path / "branding").mkdir()
    (tmp_path / "branding" / "logo.png").write_bytes(b"x" * 50)
    (tmp_path / "bingo.db3.old").write_bytes(b"x" * 7)
    for name, size in {"a.mp3": 1000, "b.mp3": 2000, "c.mp3": 3000, "dup.mp3": 1000, "stray.mp3": 400}.items():
        (clips / name).write_bytes(b"x" * size)
    with Session(engine) as session:
        user = User(username="admin", password_hash="x", is_admin=True)
        session.add(user)
        session.commit()
        songs = {}
        for key, filename, digest in [("a", "a.mp3", "h1"), ("b", "b.mp3", "h2"), ("c", "c.mp3", "h3"),
                                      ("dup", "dup.mp3", "h1"), ("gone", "gone.mp3", "h4")]:
            songs[key] = Song(owner_id=user.id, filename=filename, original_name=filename, title=key.upper(), sha256=digest)
            session.add(songs[key])
        one = Game(owner_id=user.id, name="One", code="AAAA")
        two = Game(owner_id=user.id, name="Two", code="BBBB")
        session.add(one)
        session.add(two)
        session.commit()
        for game, keys in [(one, "a b gone"), (two, "b c")]:
            for key in keys.split():
                session.add(GameSong(game_id=game.id, song_id=songs[key].id))
        session.commit()


def test_report_overall_and_per_game(app):
    data = app.state.settings.data_dir / "sample"
    _setup(data, app.state.engine)
    with Session(app.state.engine) as session:
        report = storage_report(session, data)
    parts = {p.key: p.bytes for p in report.parts}
    assert parts["audio"] == 7400 and parts["logos"] == 50 and parts["other"] == 7
    assert report.other_items == [("bingo.db3.old", 7)]
    assert report.songs == 5 and report.audio_bytes == 7000  # the missing file counts as 0
    assert (report.unused_songs, report.unused_bytes) == (1, 1000)  # dup.mp3
    assert (report.duplicate_copies, report.duplicate_bytes) == (1, 1000)
    assert report.missing_files == ["GONE"]
    assert (report.stray_files, report.stray_bytes) == (1, 400)
    games = {g.name: g for g in report.games}
    assert [g.name for g in report.games] == ["Two", "One"]  # biggest first
    assert (games["One"].songs, games["One"].audio_bytes, games["One"].own_songs, games["One"].own_bytes) == (3, 3000, 2, 1000)
    assert (games["Two"].audio_bytes, games["Two"].own_bytes, games["One"].missing) == (5000, 3000, 1)
    assert report.disk_total and report.disk_free is not None


def test_report_on_empty_folder(app, tmp_path):
    with Session(app.state.engine) as session:
        report = storage_report(session, tmp_path / "nothing")
    assert report.total_bytes == 0 and report.games == [] and report.other_items == []


def test_storage_page_is_for_administrators(app, logged_in, tmp_path):
    create_game(logged_in, seed_songs(app, logged_in, tmp_path, 12), name="Pub Night")
    page = logged_in.get("/storage")
    assert page.status_code == 200
    assert "Song library" in page.text and "Technical details" in page.text and 'href="/storage"' in page.text
    assert "Pub Night" in page.text and "Exact duplicates:</strong>\n      11 extra copies" in page.text
    add_user(app, "helper")
    with TestClient(app) as other:
        login(other, "helper")
        assert other.get("/storage").status_code == 403
        assert 'href="/storage"' not in other.get("/library").text
