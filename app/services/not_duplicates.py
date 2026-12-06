"""Pairs of songs marked as *not* duplicates on the Find duplicates page, so they stop being suggested.

A pair is stored once, smaller song id first. Song ids can be reused by SQLite after a delete, so rows for a deleted
song are removed with it, and a merge moves the merged-away songs' rows to the kept song.
"""

from itertools import combinations

from sqlmodel import Session, or_, select

from app.models import NotDuplicate
from app.services.duplicates import pair


def ignored_pairs(session: Session) -> set[tuple[int, int]]:
    return {(a, b) for a, b in session.exec(select(NotDuplicate.song_a, NotDuplicate.song_b)).all()}


def mark(session: Session, song_ids: list[int], user_id: int | None) -> int:
    """Record every pair among `song_ids` as not duplicates. Returns how many pairs were new. Doesn't commit."""
    known = ignored_pairs(session)
    added = 0
    for a, b in combinations(sorted(set(song_ids)), 2):
        if (a, b) not in known:
            session.add(NotDuplicate(song_a=a, song_b=b, marked_by=user_id))
            known.add((a, b))
            added += 1
    return added


def forget(session: Session, song_ids: list[int]) -> None:
    """Drop the rows naming any of these songs (they are being deleted). Doesn't commit."""
    ids = list(song_ids)
    for row in session.exec(select(NotDuplicate).where(or_(NotDuplicate.song_a.in_(ids), NotDuplicate.song_b.in_(ids)))).all():
        session.delete(row)


def remap(session: Session, mapping: dict[int, int]) -> None:
    """Songs in `mapping` are merged into the song they map to: their pairs now belong to that song. A pair that
    would join a song to itself, or repeat one already stored, is dropped. Doesn't commit."""
    ids = list(mapping)
    rows = session.exec(select(NotDuplicate).where(or_(NotDuplicate.song_a.in_(ids), NotDuplicate.song_b.in_(ids)))).all()
    if not rows:
        return
    moved = {row.id for row in rows}
    known = {(r.song_a, r.song_b) for r in session.exec(select(NotDuplicate)).all() if r.id not in moved}
    for row in rows:
        a, b = mapping.get(row.song_a, row.song_a), mapping.get(row.song_b, row.song_b)
        session.delete(row)
        if a != b and pair(a, b) not in known:
            known.add(pair(a, b))
            session.add(NotDuplicate(song_a=pair(a, b)[0], song_b=pair(a, b)[1], marked_by=row.marked_by,
                                     created_at=row.created_at))
    session.flush()
