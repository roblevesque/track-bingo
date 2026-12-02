"""Which cards would win the current round with the songs played so far, whether or not anyone has called bingo.

The host sees this on the console and the phone remote: it catches a paper player who hasn't noticed, and shows who
should be shouting. Pure Python: the caller passes the cards, the play order and the round's rules.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.services.checker import verify_claim
from app.services.patterns import RoundRules


@dataclass(frozen=True)
class WinningCard:
    number: int
    since: int  # the song (1-based, in play order) that completed the card; it has been a winner ever since


def winning_cards(
    cards: Iterable[tuple[int, Sequence[int]]], order: Sequence[int], played_count: int, size: int, rules: RoundRules
) -> list[WinningCard]:
    """Cards (number, cells) that win under `rules` once the first `played_count` songs of `order` have played.

    Sorted by the song that completed them, then by card number. A round whose rules are invalid has no winners.
    """
    order = list(order)[:played_count]

    def wins_after(count: int, cells: Sequence[int]) -> bool:
        return verify_claim(cells, set(order[:count]), size, rules).is_win

    found = []
    for number, cells in cards:
        if len(cells) != size * size:
            continue
        try:
            if not wins_after(len(order), cells):
                continue
        except ValueError:  # the round's rules don't fit this card size: nobody can win yet
            return []
        # Playing more songs never undoes a win, so the first winning moment can be found by halving.
        low, high = 1, len(order)
        while low < high:
            middle = (low + high) // 2
            if wins_after(middle, cells):
                high = middle
            else:
                low = middle + 1
        found.append(WinningCard(number, low))
    found.sort(key=lambda card: (card.since, card.number))
    return found
