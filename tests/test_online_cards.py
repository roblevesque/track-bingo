"""Cards kept for online players: left out of the PDF, and the only cards handed to teams that join online."""

import pytest
from sqlmodel import Session, select

from app.models import Team, Ticket
from app.services.card_ranges import format_card_ranges, parse_card_ranges, stored_numbers
from tests.conftest import (
    create_game, csrf_token, game_id_from, get_game, host_post, join_game, new_player, seed_songs, set_played_count,
)
from tests.test_pdf import page_count


def test_parse_and_format_ranges():
    assert parse_card_ranges("", 50) == []
    assert parse_card_ranges("41-45, 50;3  7–9", 50) == [3, 7, 8, 9, 41, 42, 43, 44, 45, 50]
    assert parse_card_ranges("12-10", 50) == [10, 11, 12]
    assert format_card_ranges([45, 41, 42, 43, 44, 50, 3]) == "3, 41-45, 50"
    assert stored_numbers("3, 41-45, 50") == {3, 41, 42, 43, 44, 45, 50}
    for bad in ("51", "0", "a", "4-x", "1-", "-3"):
        with pytest.raises(ValueError):
            parse_card_ranges(bad, 50)


def _game(app, client, tmp_path, tickets=6):
    game_id = game_id_from(create_game(client, seed_songs(app, client, tmp_path, 12), grid_size=3, tickets=tickets))
    return game_id


def _set(client, game_id, text):
    return client.post(f"/games/{game_id}/online-cards",
                       data={"online_cards": text, "csrf_token": csrf_token(client, f"/games/{game_id}")})


def test_online_teams_only_get_online_cards(app, logged_in, tmp_path):
    game_id = _game(app, logged_in, tmp_path)
    assert _set(logged_in, game_id, "6, 5").status_code == 200
    assert get_game(app, game_id).online_cards == "5-6"
    page = logged_in.get(f"/games/{game_id}").text
    assert "Download the 4 cards to print" in page and 'class="chip online"' in page
    host_post(logged_in, game_id, "start")
    code = get_game(app, game_id).code
    for name in ("Alpha", "Bravo"):
        assert join_game(new_player(app), code, name).status_code == 303
    third = join_game(new_player(app), code, "Charlie")
    assert "Every card kept for online players has been taken" in third.text
    with Session(app.state.engine) as session:
        held = session.exec(select(Ticket.number).join(Team, Team.ticket_id == Ticket.id).where(Team.game_id == game_id)).all()
    assert sorted(held) == [5, 6]


def test_bad_ranges_are_refused_and_empty_clears(app, logged_in, tmp_path):
    game_id = _game(app, logged_in, tmp_path)
    page = _set(logged_in, game_id, "5-9").text
    assert "cards 1 to 6" in page and get_game(app, game_id).online_cards == ""
    _set(logged_in, game_id, "1-6")
    assert logged_in.get(f"/games/{game_id}/cards.pdf").status_code == 404  # nothing left to print
    _set(logged_in, game_id, "")
    assert get_game(app, game_id).online_cards == ""


def test_pdf_leaves_out_online_cards(app, logged_in, tmp_path):
    game_id = _game(app, logged_in, tmp_path)
    full = logged_in.get(f"/games/{game_id}/cards.pdf")
    _set(logged_in, game_id, "2-6")
    fewer = logged_in.get(f"/games/{game_id}/cards.pdf")
    assert full.status_code == fewer.status_code == 200
    assert (page_count(full.content), page_count(fewer.content)) == (6, 1)  # one card per page by default


def test_unheld_online_cards_are_not_listed_as_winners(app, logged_in, tmp_path):
    game_id = _game(app, logged_in, tmp_path, tickets=4)
    _set(logged_in, game_id, "3-4")
    host_post(logged_in, game_id, "start")
    join_game(new_player(app), get_game(app, game_id).code, "Online")
    set_played_count(app, game_id, 12)
    cards = logged_in.get(f"/games/{game_id}/run/state").json()["winning_cards"]
    tickets = {c["ticket"] for c in cards}
    online_held = {c["ticket"] for c in cards if c["team"] == "Online"}
    assert {1, 2} <= tickets and len(online_held) == 1 and tickets == {1, 2} | online_held


def test_run_again_keeps_the_online_cards(app, logged_in, tmp_path):
    game_id = _game(app, logged_in, tmp_path)
    _set(logged_in, game_id, "4-6")
    host_post(logged_in, game_id, "start")
    host_post(logged_in, game_id, "finish")
    response = logged_in.post(f"/games/{game_id}/rerun", data={"csrf_token": csrf_token(logged_in, f"/games/{game_id}")},
                              follow_redirects=False)
    new_id = int(response.headers["location"].rsplit("/", 1)[1])
    assert get_game(app, new_id).online_cards == "4-6"
