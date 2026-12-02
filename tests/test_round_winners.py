"""Cards that would win the current round, for the console and the phone remote."""

from app.services.patterns import RoundRules
from app.services.round_winners import WinningCard, winning_cards
from tests.conftest import create_game, game_id_from, get_game, host_post, join_game, new_player, seed_songs, set_play_order, set_played_count

ROWS = RoundRules(mode="lines", lines_required=1, rows=True, columns=False, diagonals=False)


def test_winning_cards_and_the_song_that_completed_them():
    cards = [(1, [1, 2, 3, 4]), (2, [5, 6, 7, 8]), (3, [3, 4, 9, 10])]  # 2x2 cards
    order = [9, 3, 4, 1, 2, 5, 6]
    assert winning_cards(cards, order, 2, 2, ROWS) == []
    assert winning_cards(cards, order, 3, 2, ROWS) == [WinningCard(1, 3), WinningCard(3, 3)]  # rows of 3 and 4
    assert winning_cards(cards, order, 6, 2, ROWS) == [WinningCard(1, 3), WinningCard(3, 3)]
    assert winning_cards(cards, order, 7, 2, ROWS) == [WinningCard(1, 3), WinningCard(3, 3), WinningCard(2, 7)]


def test_full_house_and_bad_rules():
    full = RoundRules(mode="full_house")
    assert winning_cards([(1, [1, 2, 3, 4])], [4, 3, 2, 1], 4, 2, full) == [WinningCard(1, 4)]
    none = RoundRules(mode="lines", lines_required=1, rows=False, columns=False, diagonals=False)
    assert winning_cards([(1, [1, 2, 3, 4])], [1, 2, 3, 4], 4, 2, none) == []


def test_console_and_remote_list_the_winning_cards(app, logged_in, tmp_path):
    ids = seed_songs(app, logged_in, tmp_path, 12)
    game_id = game_id_from(create_game(logged_in, ids, grid_size=3, tickets=4))
    host_post(logged_in, game_id, "start")
    assert logged_in.get(f"/games/{game_id}/run/state").json()["winning_cards"] == []
    player = new_player(app)
    join_game(player, get_game(app, game_id).code, "Quizzards")
    set_played_count(app, game_id, 12)  # every song played: every card wins
    state = logged_in.get(f"/games/{game_id}/run/state").json()
    cards = state["winning_cards"]
    assert sorted(c["ticket"] for c in cards) == [1, 2, 3, 4]
    assert all(1 <= c["since"] <= 12 and c["called"] is False for c in cards)
    assert [c["team"] for c in cards].count("Quizzards") == 1
    assert [c["since"] for c in cards] == sorted(c["since"] for c in cards)
