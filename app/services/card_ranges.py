"""Lists of card numbers written as ranges, e.g. "41-50, 55": the cards a game keeps for online players.

Cards kept for online players are left out of the printed PDF, and once any are set, a team joining online only ever
gets one of them, so no team can hold a copy of a card someone has on paper. Pure Python.
"""

MAX_TEXT = 500


def parse_card_ranges(text: str, card_count: int) -> list[int]:
    """The card numbers in `text` ("41-50, 55"; spaces, commas or semicolons between parts), sorted and unique.

    Raises ValueError with a message for the host if a part isn't a number or range, or names a card the game
    doesn't have (cards are numbered 1 to `card_count`).
    """
    if len(text) > MAX_TEXT:
        raise ValueError("That list is too long. Use ranges such as 41-50.")
    numbers: set[int] = set()
    for part in text.replace(";", ",").replace(",", " ").split():
        first, dash, last = part.replace("–", "-").partition("-")
        if not first.isdigit() or (dash and not last.isdigit()):
            raise ValueError(f"“{part}” isn't a card number or a range such as 41-50.")
        low, high = int(first), int(last) if dash else int(first)
        if low > high:
            low, high = high, low
        if low < 1 or high > card_count:
            raise ValueError(f"This game has cards 1 to {card_count}, so “{part}” doesn't fit.")
        numbers.update(range(low, high + 1))
    return sorted(numbers)


def format_card_ranges(numbers) -> str:
    """The shortest way to write `numbers`: [41, 42, 43, 55] -> "41-43, 55"."""
    parts: list[str] = []
    ordered = sorted(set(numbers))
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and ordered[j + 1] == ordered[j] + 1:
            j += 1
        parts.append(str(ordered[i]) if i == j else f"{ordered[i]}-{ordered[j]}")
        i = j + 1
    return ", ".join(parts)


def stored_numbers(text: str) -> set[int]:
    """The card numbers in a value saved by the app (already checked), ignoring anything odd."""
    numbers: set[int] = set()
    for part in text.replace(",", " ").split():
        first, dash, last = part.partition("-")
        if first.isdigit() and (not dash or last.isdigit()):
            low, high = int(first), int(last) if dash else int(first)
            if high - low <= 10_000:
                numbers.update(range(low, high + 1))
    return numbers
