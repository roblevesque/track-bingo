"""Uploads that get past a proxy's size limit: songs one file at a time with a tally, game imports in pieces."""
import io
import os
import time

import pytest
from sqlmodel import Session, select

from app.models import Game
from app.services.chunked import (
    CHUNK_LIMIT, ChunkError, TotalTooLarge, WrongOffset, append_chunk, part_path, sweep,
)
from tests.conftest import all_songs, csrf_token, make_mp3
from tests.test_transfer_routes import export, make_game, second_host

UID = "0123456789abcdef0123456789abcdef"


# ---------------------------------------------------------------- the piece store


def test_pieces_append_in_order_and_a_repeat_is_noticed(tmp_path):
    path = part_path(tmp_path / "uploads", 1, UID)
    assert append_chunk(path, 0, 10, io.BytesIO(b"hello"), 100) == 5
    with pytest.raises(WrongOffset) as caught:  # the same piece again: a retry after a lost reply
        append_chunk(path, 0, 10, io.BytesIO(b"hello"), 100)
    assert caught.value.size == 5
    assert append_chunk(path, 5, 10, io.BytesIO(b"world"), 100) == 10
    assert path.read_bytes() == b"helloworld"


def test_a_piece_running_past_the_total_is_cut_back_off(tmp_path):
    path = part_path(tmp_path, 1, UID)
    append_chunk(path, 0, 8, io.BytesIO(b"abcd"), 100)
    with pytest.raises(ChunkError):
        append_chunk(path, 4, 8, io.BytesIO(b"efghij"), 100)
    assert path.read_bytes() == b"abcd"


def test_the_total_must_fit_the_limit_and_ids_must_be_ours(tmp_path):
    with pytest.raises(TotalTooLarge):
        append_chunk(part_path(tmp_path, 1, UID), 0, 101, io.BytesIO(b"x"), 100)
    for bad in ("", "../../etc", "ABCDEF0123456789", "short"):
        with pytest.raises(ChunkError):
            part_path(tmp_path, 1, bad)
    assert CHUNK_LIMIT > 16 * 1024 * 1024


def test_old_part_files_are_swept(tmp_path):
    old, new = tmp_path / "1-old.part", tmp_path / "1-new.part"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (time.time() - 13 * 3600,) * 2)
    assert sweep(tmp_path) == 1
    assert not old.exists() and new.exists()


# ---------------------------------------------------------------- game imports in pieces


def send_in_pieces(client, data, upload_id=UID, size=1000):
    token = csrf_token(client, "/games")
    offset = 0
    while offset < len(data):
        response = client.post("/games/import/chunk", data={
            "csrf_token": token, "upload_id": upload_id, "offset": offset, "total": len(data),
        }, files={"chunk": ("piece", data[offset:offset + size], "application/octet-stream")})
        assert response.status_code == 200, response.text
        offset = response.json()["size"]
    return token


def test_a_bundle_sent_in_pieces_imports_like_a_whole_one(app, logged_in, tmp_path):
    original = make_game(app, logged_in, tmp_path)
    bundle = export(logged_in, original).content
    token = send_in_pieces(logged_in, bundle, size=len(bundle) // 3 + 1)
    response = logged_in.post("/games/import/finish", data={"csrf_token": token, "upload_id": UID, "total": len(bundle)})
    target = response.json()["redirect"]
    assert target.startswith("/games/") and target != f"/games/{original}"
    assert "Game imported with a new join code" in logged_in.get(target).text
    assert list(app.state.settings.uploads_dir.glob("*.part")) == []  # tidied away
    with Session(app.state.engine) as session:
        assert len(session.exec(select(Game)).all()) == 2


def test_a_repeated_piece_gets_409_with_where_to_carry_on(app, logged_in):
    token = csrf_token(logged_in, "/games")
    fields = {"csrf_token": token, "upload_id": UID, "offset": 0, "total": 10}
    assert logged_in.post("/games/import/chunk", data=fields, files={"chunk": ("p", b"hello")}).json() == {"size": 5}
    again = logged_in.post("/games/import/chunk", data=fields, files={"chunk": ("p", b"hello")})
    assert again.status_code == 409 and again.json()["size"] == 5


def test_an_incomplete_upload_is_not_imported(app, logged_in, tmp_path):
    original = make_game(app, logged_in, tmp_path)
    bundle = export(logged_in, original).content
    token = send_in_pieces(logged_in, bundle[:500])
    response = logged_in.post("/games/import/finish", data={"csrf_token": token, "upload_id": UID, "total": len(bundle)})
    assert response.json()["redirect"] == "/games"
    assert "arrive complete" in logged_in.get("/games").text
    assert list(app.state.settings.uploads_dir.glob("*.part")) == []


def test_a_cancelled_import_leaves_nothing(app, logged_in):
    token = send_in_pieces(logged_in, b"x" * 1500)
    assert len(list(app.state.settings.uploads_dir.glob("*.part"))) == 1
    assert logged_in.post("/games/import/discard", data={"csrf_token": token, "upload_id": UID}).json() == {"ok": True}
    assert list(app.state.settings.uploads_dir.glob("*.part")) == []


def test_pieces_over_the_import_limit_are_refused(app, logged_in):
    limit = app.state.settings.max_import_bytes
    response = logged_in.post("/games/import/chunk", data={
        "csrf_token": csrf_token(logged_in, "/games"), "upload_id": UID, "offset": 0, "total": limit + 1,
    }, files={"chunk": ("p", b"x")})
    assert response.status_code == 413 and "limit" in response.json()["error"]


def test_pieces_need_the_csrf_token_and_an_account_that_can_create_games(app, logged_in):
    fields = {"upload_id": UID, "offset": 0, "total": 5}
    assert logged_in.post("/games/import/chunk", data=fields, files={"chunk": ("p", b"hello")}).status_code in (400, 403)
    other = second_host(app)
    with Session(app.state.engine) as session:
        from app.models import User
        user = session.exec(select(User).where(User.username == "other")).one()
        user.can_create_games = False
        session.add(user)
        session.commit()
    fields["csrf_token"] = csrf_token(other, "/games")
    assert other.post("/games/import/chunk", data=fields, files={"chunk": ("p", b"hello")}).status_code == 403


def test_one_account_cannot_finish_anothers_upload(app, logged_in, tmp_path):
    original = make_game(app, logged_in, tmp_path)
    bundle = export(logged_in, original).content
    send_in_pieces(logged_in, bundle, size=len(bundle))
    other = second_host(app)
    response = other.post("/games/import/finish",
                          data={"csrf_token": csrf_token(other, "/games"), "upload_id": UID, "total": len(bundle)})
    assert response.json()["redirect"] == "/games"  # the part file is named after its account
    assert len(list(app.state.settings.uploads_dir.glob("*.part"))) == 1


def test_the_import_form_is_set_up_for_pieces(logged_in):
    page = logged_in.get("/games").text
    assert "data-chunked-import" in page and "data-chunk-bytes=" in page and "Cancel import" in page


# ---------------------------------------------------------------- songs one file at a time


def send_song(client, path, upload_id=UID, plan_id=""):
    return client.post("/library/upload", data={
        "csrf_token": csrf_token(client, "/library"), "upload_id": upload_id, "tags": "pub", "plan_id": plan_id,
    }, files=[("files", (path.name, path.read_bytes(), "audio/mpeg"))], headers={"x-requested-with": "xhr"})


def finish(client, **fields):
    data = {"csrf_token": csrf_token(client, "/library"), "upload_id": UID, **fields}
    return client.post("/library/upload/finish", data=data)


def test_songs_sent_one_by_one_are_reported_together(app, logged_in, tmp_path):
    for n in range(3):
        reply = send_song(logged_in, make_mp3(tmp_path / f"s{n}.mp3", title=f"Song {n}", artist="Band"))
        assert reply.status_code == 200 and reply.json()["added"] == 1
    bad = tmp_path / "notes.txt"
    bad.write_bytes(b"not audio")
    assert send_song(logged_in, bad).json()["problems"]
    assert finish(logged_in).json() == {"redirect": "/library"}
    page = logged_in.get("/library").text
    assert "Added 3 songs." in page and "notes.txt: only MP3 and Ogg" in page
    assert page.count("Added 3 songs") == 1  # one summary, not one message per file
    assert [s.tag_list for s in all_songs(app)] == [["pub"]] * 3


def test_a_cancelled_upload_says_what_was_kept(app, logged_in, tmp_path):
    send_song(logged_in, make_mp3(tmp_path / "a.mp3", title="Kept"))
    finish(logged_in, cancelled="1", not_sent="4")
    page = logged_in.get("/library").text
    assert "Upload cancelled" in page and "4 file(s) were not uploaded" in page and "Added 1 song." in page
    assert len(all_songs(app)) == 1


def test_files_the_page_never_sent_are_named(app, logged_in):
    finish(logged_in, too_large=["huge.mp3"], failed=["flaky.mp3"], unsure=["maybe.mp3"])
    page = logged_in.get("/library").text
    assert "huge.mp3: larger than 50 MB" in page and "flaky.mp3: the upload was interrupted" in page
    assert "maybe.mp3: the connection dropped" in page


def test_a_new_upload_starts_a_new_tally(app, logged_in, tmp_path):
    send_song(logged_in, make_mp3(tmp_path / "a.mp3", title="First"), upload_id="a" * 32)
    send_song(logged_in, make_mp3(tmp_path / "b.mp3", title="Second"), upload_id="b" * 32)
    response = logged_in.post("/library/upload/finish",
                              data={"csrf_token": csrf_token(logged_in, "/library"), "upload_id": "b" * 32})
    assert response.status_code == 200
    assert "Added 1 song." in logged_in.get("/library").text


def test_the_song_form_offers_cancel_and_knows_the_size_limit(logged_in):
    page = logged_in.get("/library").text
    assert "data-upload-cancel" in page and f'data-max-bytes="{50 * 1024 * 1024}"' in page
