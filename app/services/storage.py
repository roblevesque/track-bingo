"""How much disk space the app uses, overall and per game (the administrator's Storage page).

Everything lives in the data folder: the database, the uploaded clips, ticket logos and the session key. A song's file
is stored once however many games use it, so per-game figures overlap; "only in this game" counts the songs no other
game uses. Only reads: nothing here changes or deletes anything.
"""

import os
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from sqlmodel import Session, func, select

from app.models import Claim, Game, GameSong, Plan, Song, Team, Ticket, User

DB_NAMES = ("bingo.db3", "bingo.db3-wal", "bingo.db3-shm")
KNOWN = {*DB_NAMES, "clips", "branding", "uploads", "secret_key"}


def human_size(size: int | float) -> str:
    """Bytes as people read them: "0 bytes", "820 KB", "4.2 MB", "1.35 GB" (1 KB = 1000 bytes, like disk makers)."""
    if size < 1000:
        return f"{int(size)} byte{'' if size == 1 else 's'}"
    for unit in ("KB", "MB", "GB", "TB"):
        size /= 1000
        if size < 1000 or unit == "TB":
            return f"{size:.0f} {unit}" if size >= 100 else f"{size:.1f} {unit}" if size >= 10 else f"{size:.2f} {unit}"
    raise AssertionError("unreachable")


def percent(part: int, whole: int) -> float:
    return 0.0 if whole <= 0 else min(100.0, 100.0 * part / whole)


def files_in(folder: Path) -> dict[str, int]:
    """Name -> size of each file directly inside `folder` ({} if it doesn't exist)."""
    try:
        with os.scandir(folder) as entries:
            return {e.name: e.stat().st_size for e in entries if e.is_file(follow_symlinks=False)}
    except (FileNotFoundError, NotADirectoryError):
        return {}


def tree_size(path: Path) -> int:
    """Total size of a file, or of every file under a folder."""
    if path.is_file():
        return path.stat().st_size
    total = 0
    for root, _dirs, names in os.walk(path):
        for name in names:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


@dataclass
class Part:
    """One slice of the data folder."""

    key: str
    label: str
    bytes: int
    note: str = ""


@dataclass
class GameStorage:
    id: int
    name: str
    status: str
    owner: str
    songs: int
    audio_bytes: int  # every song in the game's pool
    own_songs: int  # songs no other game uses
    own_bytes: int
    cards: int
    teams: int
    missing: int  # songs whose file isn't there


@dataclass
class StorageReport:
    data_dir: str
    parts: list[Part]
    total_bytes: int
    disk_total: int | None
    disk_free: int | None
    songs: int
    audio_bytes: int
    unused_songs: int  # in no game
    unused_bytes: int
    duplicate_copies: int  # byte-identical extra copies of a song
    duplicate_bytes: int
    missing_files: list[str]  # song titles whose audio file is gone
    stray_files: int  # files in clips/ that no song uses
    stray_bytes: int
    other_items: list[tuple[str, int]]  # unexpected things in the data folder, with their size
    counts: dict[str, int] = field(default_factory=dict)  # database rows, by what they are
    games: list[GameStorage] = field(default_factory=list)

    @property
    def disk_used(self) -> int | None:
        return None if self.disk_total is None or self.disk_free is None else self.disk_total - self.disk_free


def storage_report(session: Session, data_dir: Path) -> StorageReport:
    data_dir = Path(data_dir)
    clip_sizes = files_in(data_dir / "clips")
    songs = session.exec(select(Song.id, Song.filename, Song.title, Song.sha256)).all()
    size_of = {sid: clip_sizes.get(filename, 0) for sid, filename, _t, _h in songs}
    missing_ids = {sid for sid, filename, _t, _h in songs if filename not in clip_sizes}
    used_names = {filename for _sid, filename, _t, _h in songs}

    games_of: dict[int, set[int]] = defaultdict(set)  # song id -> games using it
    pool: dict[int, list[int]] = defaultdict(list)  # game id -> song ids
    for game_id, song_id in session.exec(select(GameSong.game_id, GameSong.song_id)).all():
        games_of[song_id].add(game_id)
        pool[game_id].append(song_id)

    def count_by_game(model) -> Counter:
        rows = session.exec(select(model.game_id, func.count()).group_by(model.game_id)).all()
        return Counter(dict(rows))

    cards, teams = count_by_game(Ticket), count_by_game(Team)
    owners = dict(session.exec(select(User.id, User.username)).all())
    games = []
    for game in session.exec(select(Game)).all():
        ids = pool.get(game.id, [])
        own = [s for s in ids if games_of[s] == {game.id}]
        games.append(GameStorage(
            id=game.id, name=game.name, status=game.status, owner=owners.get(game.owner_id, "?"),
            songs=len(ids), audio_bytes=sum(size_of.get(s, 0) for s in ids),
            own_songs=len(own), own_bytes=sum(size_of.get(s, 0) for s in own),
            cards=cards[game.id], teams=teams[game.id], missing=sum(1 for s in ids if s in missing_ids),
        ))
    games.sort(key=lambda g: (-g.audio_bytes, g.name.lower()))

    unused = [sid for sid, *_ in songs if sid not in games_of]
    by_hash: dict[str, list[int]] = defaultdict(list)
    for sid, _f, _t, digest in songs:
        if digest and sid not in missing_ids:
            by_hash[digest].append(sid)
    extra_copies = [sid for ids in by_hash.values() for sid in sorted(ids)[1:]]
    stray = {name: size for name, size in clip_sizes.items() if name not in used_names}

    audio_bytes = sum(clip_sizes.values())
    db_bytes = sum(files_in(data_dir).get(name, 0) for name in DB_NAMES)
    logo_bytes = sum(files_in(data_dir / "branding").values())
    other_items = []
    try:
        for entry in sorted(data_dir.iterdir(), key=lambda p: p.name.lower()):
            if entry.name not in KNOWN:
                other_items.append((entry.name + ("/" if entry.is_dir() else ""), tree_size(entry)))
    except FileNotFoundError:
        pass
    other_bytes = (sum(size for _n, size in other_items) + files_in(data_dir).get("secret_key", 0)
                   + tree_size(data_dir / "uploads"))
    parts = [
        Part("audio", "Song clips", audio_bytes, f"{len(clip_sizes)} audio file{'' if len(clip_sizes) == 1 else 's'}"),
        Part("database", "Database", db_bytes, "games, cards, teams, song details, plans and accounts"),
        Part("logos", "Ticket logos", logo_bytes, "from the Branding page"),
        Part("other", "Other files", other_bytes, "the session key, game imports still arriving and anything else in the data folder"),
    ]
    try:
        disk = shutil.disk_usage(data_dir)
        disk_total, disk_free = disk.total, disk.free
    except OSError:
        disk_total = disk_free = None

    def rows(model) -> int:
        return session.exec(select(func.count()).select_from(model)).one()

    return StorageReport(
        data_dir=str(data_dir), parts=parts, total_bytes=sum(p.bytes for p in parts),
        disk_total=disk_total, disk_free=disk_free,
        songs=len(songs), audio_bytes=sum(size_of.values()),
        unused_songs=len(unused), unused_bytes=sum(size_of[s] for s in unused),
        duplicate_copies=len(extra_copies), duplicate_bytes=sum(size_of[s] for s in extra_copies),
        missing_files=sorted((title for sid, _f, title, _h in songs if sid in missing_ids), key=str.lower),
        stray_files=len(stray), stray_bytes=sum(stray.values()), other_items=other_items,
        counts={"Songs": len(songs), "Games": len(games), "Cards": rows(Ticket), "Teams": rows(Team),
                "Bingo calls": rows(Claim), "Plans": rows(Plan), "Accounts": len(owners)},
        games=games,
    )
