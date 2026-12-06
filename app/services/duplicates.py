"""Spotting songs that are probably already in the library. Pure functions.

Two kinds of match: the *same file* (identical audio bytes, by checksum) and the *same song*: a close title by a close
artist once case, accents, brackets such as "(Remastered)", a leading "The" and numbers written as words or digits
("10" = "ten") are ignored. Long titles may differ by a typo or so ("Ten Thousand Fists" vs "10 Thousand Fist"); short
ones must be nearly identical, since "Love Me Do" and "Love Me Too" are different songs. The second kind is a
suggestion, not a certainty: a live version can look like the studio one, and pairs someone marked as *not*
duplicates are left out."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from app.services.planner import ARTIST_SAME, TITLE_SURE, normalize, similarity

SAME_FILE, SAME_SONG = "file", "song"
TITLE_LONG = 16  # normalised characters from which a title gets a little more leeway
TITLE_LONG_CLOSE = 0.86  # how alike two long titles must be (short ones need TITLE_SURE)

_NUMBERS = {
    "0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
    "8": "eight", "9": "nine", "10": "ten", "11": "eleven", "12": "twelve", "13": "thirteen", "14": "fourteen",
    "15": "fifteen", "16": "sixteen", "17": "seventeen", "18": "eighteen", "19": "nineteen", "20": "twenty",
    "30": "thirty", "40": "forty", "50": "fifty", "60": "sixty", "70": "seventy", "80": "eighty", "90": "ninety",
    "100": "hundred", "1000": "thousand", "1st": "first", "2nd": "second", "3rd": "third", "4th": "fourth",
    "5th": "fifth", "6th": "sixth", "7th": "seventh", "8th": "eighth", "9th": "ninth", "10th": "tenth",
}


def loose(text: str, *, is_artist: bool = False) -> str:
    """`normalize`, then numbers as words: "10 Thousand Fists" and "Ten Thousand Fists" come out the same."""
    return " ".join(_NUMBERS.get(word, word) for word in normalize(text, is_artist=is_artist).split())


def titles_close(a: str, b: str) -> bool:
    """Two normalised titles that are probably the same song's."""
    if a == b:
        return True
    needed = TITLE_LONG_CLOSE if min(len(a), len(b)) >= TITLE_LONG else TITLE_SURE
    return similarity(a, b) >= needed


def _alike(target: str, others: Iterable[str], needed) -> Iterable[str]:
    """The strings in `others` at least `needed(target, other)` alike to `target`, as `similarity` scores them, but
    sharing one matcher for `target` (much faster across a whole library)."""
    matcher = SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(target)
    for other in others:
        if other == target:
            yield other
            continue
        if not other or abs(len(other) - len(target)) > 0.45 * max(len(other), len(target)):
            continue
        matcher.set_seq1(other)
        threshold = needed(target, other)
        if matcher.real_quick_ratio() >= threshold and matcher.quick_ratio() >= threshold and matcher.ratio() >= threshold:
            yield other


def _title_needed(a: str, b: str) -> float:
    return TITLE_LONG_CLOSE if min(len(a), len(b)) >= TITLE_LONG else TITLE_SURE


def pair(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


@dataclass
class Entry:
    id: int
    title: str
    artist: str = ""
    sha256: str = ""
    title_norm: str = field(init=False, default="")
    artist_norm: str = field(init=False, default="")

    def __post_init__(self) -> None:
        self.title_norm = loose(self.title)
        self.artist_norm = loose(self.artist, is_artist=True)


def same_song(title_norm: str, artist_norm: str, other: Entry) -> bool:
    if not title_norm or not other.title_norm:
        return False
    if artist_norm and other.artist_norm:
        return titles_close(title_norm, other.title_norm) and (
            artist_norm == other.artist_norm or similarity(artist_norm, other.artist_norm) >= ARTIST_SAME)
    # One side has no artist: only an identical title counts, or a different artist's song of the same name would be flagged.
    return title_norm == other.title_norm


def find_duplicate(title: str, artist: str, sha256: str, library: list[Entry]) -> tuple[str, Entry] | None:
    """The existing song this one is probably a copy of, with why: the same file, else the same song."""
    if sha256:
        for entry in library:
            if entry.sha256 == sha256:
                return SAME_FILE, entry
    t_norm, a_norm = loose(title), loose(artist, is_artist=True)
    for entry in library:
        if same_song(t_norm, a_norm, entry):
            return SAME_SONG, entry
    return None


def describe(kind: str, entry: Entry) -> str:
    who = f"“{entry.title}”" + (f" by {entry.artist}" if entry.artist else "")
    return f"is the same file as {who}" if kind == SAME_FILE else f"may be a copy of {who}"


@dataclass
class Group:
    kind: str
    entries: list[Entry]


def _bigrams(text: str) -> set[str]:
    return {text[i:i + 2] for i in range(len(text) - 1)} or {text}


def _close_artists(artists: list[str]) -> dict[str, list[str]]:
    """For each artist, the later ones (in `artists` order) whose names are alike. Only names sharing a good share
    of their letter pairs are compared properly, which keeps a big library quick."""
    grams = [_bigrams(a) for a in artists]
    index: dict[str, list[int]] = {}
    for i, gs in enumerate(grams):
        for g in gs:
            index.setdefault(g, []).append(i)
    close: dict[str, list[str]] = {}
    for i, first in enumerate(artists):
        shared: dict[int, int] = {}
        for g in grams[i]:
            for j in index[g]:
                if j > i:
                    shared[j] = shared.get(j, 0) + 1
        wanted = [artists[j] for j, n in shared.items() if n >= 0.4 * min(len(grams[i]), len(grams[j]))]
        close[first] = list(_alike(first, wanted, lambda _a, _b: ARTIST_SAME))
    return close


def _candidate_pairs(library: list[Entry]) -> Iterable[tuple[Entry, Entry]]:
    """Pairs of songs that might be the same song, without comparing every title with every other: only titles by
    close artists, plus songs with no artist against identical titles."""
    by_artist: dict[str, list[Entry]] = {}
    by_title: dict[str, list[Entry]] = {}
    for entry in library:
        if entry.title_norm:
            by_artist.setdefault(entry.artist_norm, []).append(entry)
            by_title.setdefault(entry.title_norm, []).append(entry)
    artists = sorted(a for a in by_artist if a)
    for first, others in _close_artists(artists).items():
        close = [first, *others]
        songs = [e for a in close for e in by_artist[a]]
        for x in range(len(by_artist[first])):  # each pair once: songs by `first` against the rest of the cluster
            song = songs[x]
            rest = songs[x + 1:]
            titles = set(_alike(song.title_norm, {e.title_norm for e in rest}, _title_needed))
            for other in rest:
                if other.title_norm in titles:
                    yield song, other
    for entry in by_artist.get("", []):  # no artist: only an identical title counts
        for other in by_title[entry.title_norm]:
            if other.id != entry.id:
                yield entry, other


def duplicate_groups(library: list[Entry], ignored: set[tuple[int, int]] = frozenset()) -> list[Group]:
    """Songs that are probably copies of each other: identical files first, then close titles by close artists.

    `ignored` holds (smaller id, larger id) pairs marked as not duplicates; such a pair never links two songs (they can
    still share a group through a third song that matches both). A group whose songs all share one file is an
    identical-file group; any other is a same-song group.
    """
    parent = {e.id: e.id for e in library}

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def link(a: Entry, b: Entry) -> None:
        if a.id != b.id and pair(a.id, b.id) not in ignored:
            parent[root(a.id)] = root(b.id)

    by_file: dict[str, list[Entry]] = {}
    for entry in library:
        if entry.sha256:
            by_file.setdefault(entry.sha256, []).append(entry)
    for entries in by_file.values():
        for x in range(len(entries)):
            for y in range(x + 1, len(entries)):
                link(entries[x], entries[y])
    for a, b in _candidate_pairs(library):
        link(a, b)  # candidates are already close in title and artist

    members: dict[int, list[Entry]] = {}
    for entry in library:
        members.setdefault(root(entry.id), []).append(entry)
    groups = []
    for entries in members.values():
        if len(entries) > 1:
            entries.sort(key=lambda e: e.id)
            kind = SAME_FILE if entries[0].sha256 and len({e.sha256 for e in entries}) == 1 else SAME_SONG
            groups.append(Group(kind, entries))
    groups.sort(key=lambda g: (g.kind != SAME_FILE, g.entries[0].title_norm, g.entries[0].id))
    return groups
