"""Database models.

Phase 1: hosts and their song library. Phase 2: games, ticket pools, tickets and rounds.
Phase 3: teams (players) and claims.
"""

from datetime import datetime, timezone

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.services.patterns import RoundRules, ShapeDef, parse_cells, shapes_from_json


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True, max_length=32)
    password_hash: str
    created_at: datetime = Field(default_factory=utcnow)
    is_admin: bool = False  # can add and manage users
    can_create_games: bool = True  # can create games (including by import or run again)
    is_active: bool = True  # a disabled account can't log in
    must_change_password: bool = False  # set for generated passwords: chosen again at first login
    token_version: int = 0  # bumped to end every open session of this account


class Song(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id", index=True)
    filename: str = Field(unique=True)  # server-generated name inside data/clips/
    original_name: str
    title: str = Field(max_length=200)
    artist: str = Field(default="", max_length=200)
    tags: str = ""  # normalised, comma-separated
    fun_fact: str = Field(default="", max_length=500)  # a note for the host, shown on the console and phone remote
    duration_ms: int | None = None
    sha256: str = ""  # of the audio file; lets exported games find songs that are already in a library
    # Non-destructive play window: the file is never re-encoded.
    start_ms: int = 0
    end_ms: int | None = None  # None = play to the end
    auto_fill: bool = True  # when one end of the play window is captured, fill in the other from the default clip length
    # Evening out volumes (app/services/loudness.py): the clip window's measured loudness in LUFS, the window it was
    # measured for ("start:end"), and the host's own nudge in dB.
    loudness_db: float | None = None
    loudness_for: str = ""
    volume_adjust_db: float = 0.0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime | None = None  # when the song was last edited; None until it has been

    @property
    def tag_list(self) -> list[str]:
        return [tag for tag in self.tags.split(",") if tag]


class AppSetting(SQLModel, table=True):
    """Site-wide settings, shared by every account (a key and a text value)."""

    key: str = Field(primary_key=True)
    value: str = ""


class WinShape(SQLModel, table=True):
    """A custom winning pattern, defined once and ticked per round. It fits cards of one grid size."""

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=40)
    size: int = Field(index=True)  # grid size it was drawn for
    cells: str = ""  # comma-separated row-major positions

    @property
    def cell_list(self) -> tuple[int, ...]:
        return parse_cells(self.cells)

    def as_def(self) -> ShapeDef:
        return ShapeDef(self.name, self.cell_list)


class Branding(SQLModel, table=True):
    """A host's ticket branding, applied to the printed PDF and to the on-screen tickets."""

    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id", unique=True, index=True)
    header_text: str = Field(default="", max_length=80)  # shown instead of the game name
    footer_text: str = Field(default="", max_length=400)
    accent_color: str = ""  # "#rrggbb", or "" for none
    logo_filename: str = ""  # a PNG inside data/branding/, or "" for none
    text_style_json: str = ""  # how song and band names print (services.cardtext); "" = the defaults
    updated_at: datetime = Field(default_factory=utcnow)


class Game(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id", index=True)
    name: str = Field(max_length=100)
    code: str = Field(index=True, unique=True, max_length=8)  # what players type to join
    status: str = "draft"  # draft -> active -> finished (the play loop is phase 3)
    grid_size: int = 5  # tickets are grid_size x grid_size
    # Phase 3 play state, created now so the table won't need altering later.
    play_order: list[int] = Field(default_factory=list, sa_column=Column(JSON))
    current_index: int = 0  # how many songs have been played: the played songs are play_order[:current_index]
    current_round: int = 1  # Round.number the host is currently running
    # "Run again" copies a game into a new Game in the same series. series_id is the first
    # run's id (None if never re-run); it is deliberately not a foreign key so that deleting
    # one run can't break the others.
    series_id: int | None = None
    run_number: int = 1
    remote_code: str = ""  # pairing code for the phone remote; empty means the remote is off
    ticket_footer: str = ""  # printed at the foot of this game's tickets; empty falls back to the host's branding footer
    card_content: str = "both"  # what a card square shows: "both" (song and band), "artist" (band only) or "title"
    # Card numbers kept for online players, as ranges ("41-50, 55"; services.card_ranges). They are left out of the
    # PDF, and when any are set, teams joining online only get these. Empty: online teams may get any card.
    online_cards: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class GameSong(SQLModel, table=True):
    """The song pool for a game."""

    game_id: int = Field(foreign_key="game.id", primary_key=True)
    song_id: int = Field(foreign_key="song.id", primary_key=True, index=True)


class Ticket(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("game_id", "number"),)

    id: int | None = Field(default=None, primary_key=True)
    game_id: int = Field(foreign_key="game.id", index=True)
    number: int  # 1..N within the game
    cells: list[int] = Field(default_factory=list, sa_column=Column(JSON))  # song ids, row-major


class Round(SQLModel, table=True):
    """One round of a game. The host chooses what counts as a win, per round,
    and can change it as the game progresses."""

    id: int | None = Field(default=None, primary_key=True)
    game_id: int = Field(foreign_key="game.id", index=True)
    number: int
    name: str = Field(default="", max_length=60)
    mode: str = "lines"  # "lines" or "full_house"
    lines_required: int = 1
    rows: bool = True
    columns: bool = False
    diagonals: bool = False
    # Custom shapes, copied into the round when ticked so the round keeps working if the shape is later
    # changed or deleted: a JSON list of {"name", "cells"}, or "" for none.
    shapes_json: str = ""

    def rules(self) -> RoundRules:
        return RoundRules(
            mode=self.mode,
            lines_required=self.lines_required,
            rows=self.rows,
            columns=self.columns,
            diagonals=self.diagonals,
            shapes=shapes_from_json(self.shapes_json),
        )


class Team(SQLModel, table=True):
    """A joined player. Teams have no account: a signed cookie remembers which team a browser is."""

    __table_args__ = (UniqueConstraint("game_id", "name_key"), UniqueConstraint("ticket_id"))

    id: int | None = Field(default=None, primary_key=True)
    game_id: int = Field(foreign_key="game.id", index=True)
    ticket_id: int = Field(foreign_key="ticket.id")
    name: str = Field(max_length=30)
    name_key: str = Field(max_length=30)  # case-folded name, for uniqueness within a game
    marks: list[int] = Field(default_factory=list, sa_column=Column(JSON))  # squares the team has tapped
    created_at: datetime = Field(default_factory=utcnow)


class Claim(SQLModel, table=True):
    """A team calling bingo. Only decided claims are stored ("win" or "rejected")."""

    id: int | None = Field(default=None, primary_key=True)
    game_id: int = Field(foreign_key="game.id", index=True)
    team_id: int = Field(foreign_key="team.id", index=True)
    round_number: int  # a snapshot, so later edits to rounds don't rewrite history
    round_name: str = ""
    status: str  # "win" or "rejected"
    songs_played: int  # songs played when the claim arrived; equal values are ties
    detail: str = ""  # for the host: which lines were complete, or how far short it was
    created_at: datetime = Field(default_factory=utcnow)


class Plan(SQLModel, table=True):
    """A saved playlist plan: the sheet, how its columns were read, and the choices made about it.

    Which songs are ready is never stored: it is worked out from the library each time the plan is opened, so a
    song uploaded later turns its line from "to get" to "ready" by itself. Only the host's decisions are kept
    (keyed by the line's artist and song, so replacing or reordering the sheet keeps them)."""

    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id", index=True)
    name: str = Field(max_length=100)
    tag: str = Field(default="", max_length=40)  # the theme tag: added to songs uploaded for the plan and to its ready songs
    raw: str = ""  # the sheet, tab separated
    roles: str = ""  # artist/song/ignore for each column, comma separated
    has_header: bool = False
    overuse: int = 3
    choices_json: str = "{}"  # line key -> chosen song id (0 = none of the library's songs)
    skipped_json: str = "[]"  # line keys the host dropped from the plan
    game_id: int | None = None  # the game made from the plan, if any
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class NotDuplicate(SQLModel, table=True):
    """Two songs someone marked as *not* copies of each other on the Find duplicates page, so they aren't suggested
    again. Stored once per pair, smaller id first. Rows go when either song is deleted; a merge moves them to the
    kept song."""

    __tablename__ = "not_duplicate"
    __table_args__ = (UniqueConstraint("song_a", "song_b"),)

    id: int | None = Field(default=None, primary_key=True)
    song_a: int = Field(foreign_key="song.id", index=True)
    song_b: int = Field(foreign_key="song.id", index=True)
    marked_by: int | None = Field(default=None, foreign_key="user.id")
    created_at: datetime = Field(default_factory=utcnow)
