"""JSON snapshots of a running game, sent to players and to the host console.

The player snapshot deliberately contains no song titles or ids: players must hear
the music, not read it. Only the host snapshot names the songs that were played.
"""

from sqlalchemy import func
from sqlmodel import Session, select

from app.models import Claim, Game, GameSong, Round, Song, Team, Ticket
from app.services.card_ranges import stored_numbers
from app.services.effects import available_effects
from app.services.events import HOST, PLAYERS, REMOTE, Event, Hub
from app.services.loudness import is_measured, playback_gain_db
from app.services.patterns import describe_rules
from app.services.shapes_store import shapes_for_size
from app.services.playlist import played_ids
from app.services.remote import remote_view
from app.services.round_winners import winning_cards


def audio_url(song_id: int) -> str:
    return f"/library/{song_id}/audio"


def round_name(r: Round) -> str:
    return r.name or f"Round {r.number}"


def _rounds(session: Session, game: Game) -> list[Round]:
    return list(session.exec(select(Round).where(Round.game_id == game.id).order_by(Round.number)).all())


def _round_view(r: Round, size: int) -> dict:
    return {
        "id": r.id,
        "number": r.number,
        "name": round_name(r),
        "text": describe_rules(r.rules(), size),
        "mode": r.mode,
        "lines_required": r.lines_required,
        "rows": r.rows,
        "columns": r.columns,
        "diagonals": r.diagonals,
        "shapes": [{"name": shape.name, "cells": list(shape.cells)} for shape in r.rules().shapes],
    }


def _winners(session: Session, game: Game) -> list[dict]:
    rows = session.exec(
        select(Claim, Team.name)
        .join(Team, Team.id == Claim.team_id)
        .where(Claim.game_id == game.id, Claim.status == "win")
        .order_by(Claim.id)
    ).all()
    by_round: dict[int, dict] = {}
    for claim, team_name in rows:
        entry = by_round.setdefault(
            claim.round_number, {"round": claim.round_number, "round_name": claim.round_name, "teams": []}
        )
        entry["teams"].append(team_name)
    return list(by_round.values())


def _pool_size(session: Session, game: Game) -> int:
    return session.exec(select(func.count(GameSong.song_id)).where(GameSong.game_id == game.id)).one()


def public_state(session: Session, game: Game) -> dict:
    rounds = _rounds(session, game)
    current = next((r for r in rounds if r.number == game.current_round), None)
    return {
        "status": game.status,
        "round": _round_view(current, game.grid_size) if current else None,
        "songs_played": game.current_index,
        "total_songs": len(game.play_order) or _pool_size(session, game),
        "winners": _winners(session, game),
    }


def _winning_cards(session: Session, game: Game, current: Round | None, teams: list, claims: list) -> list[dict]:
    """Every card that wins the current round with the songs played so far, called or not (host and phone only)."""
    if game.status != "active" or current is None or game.current_index == 0:
        return []
    tickets = session.exec(select(Ticket.number, Ticket.cells).where(Ticket.game_id == game.id)).all()
    team_of = {number: team.name for team, number in teams}
    called = {number for claim, _name, number in claims if claim.status == "win"}
    online = stored_numbers(game.online_cards)
    in_play = [(n, list(cells)) for n, cells in tickets if n in team_of or n not in online]  # unheld online cards aren't
    return [
        {"ticket": card.number, "since": card.since, "team": team_of.get(card.number), "called": card.number in called}
        for card in winning_cards(in_play, game.play_order, game.current_index, game.grid_size, current.rules())
    ]


def host_state(session: Session, game: Game, join_url: str, remote: dict | None = None) -> dict:
    order = list(game.play_order)
    songs = {}
    if order:
        songs = {s.id: s for s in session.exec(select(Song).where(Song.id.in_(order))).all()}

    def song_view(song_id: int) -> dict | None:
        song = songs.get(song_id)
        if song is None:
            return None
        return {
            "id": song.id,
            "title": song.title,
            "artist": song.artist,
            "fun_fact": song.fun_fact,
            "audio_url": audio_url(song.id),
            "start_ms": song.start_ms,
            "end_ms": song.end_ms,
            "gain_db": playback_gain_db(song),  # the console plays the clip this much louder (or quieter, if negative)
        }

    played = played_ids(order, game.current_index)
    rounds = _rounds(session, game)
    current = next((r for r in rounds if r.number == game.current_round), None)
    teams = session.exec(
        select(Team, Ticket.number).join(Ticket, Ticket.id == Team.ticket_id).where(Team.game_id == game.id).order_by(Team.id)
    ).all()
    claims = session.exec(
        select(Claim, Team.name, Ticket.number)
        .join(Team, Team.id == Claim.team_id)
        .join(Ticket, Ticket.id == Team.ticket_id)
        .where(Claim.game_id == game.id, Claim.round_number == game.current_round)
        .order_by(Claim.id.desc())
    ).all()
    return {
        "game": {"id": game.id, "name": game.name, "code": game.code, "status": game.status, "grid_size": game.grid_size},
        "join_url": join_url,
        "round": _round_view(current, game.grid_size) if current else None,
        "rounds": [_round_view(r, game.grid_size) for r in rounds],
        # The global shapes that fit this card size, for ticking per round in the rules form.
        "shapes": [{"id": s.id, "name": s.name, "cells": list(s.cell_list)} for s in shapes_for_size(session, game.grid_size)],
        "songs_played": game.current_index,
        "total_songs": len(order) or _pool_size(session, game),
        "current_song": song_view(played[-1]) if played else None,
        "next_song": song_view(order[game.current_index]) if game.current_index < len(order) else None,
        "played": [
            {"n": n, **view}
            for n, view in reversed([(i + 1, song_view(sid)) for i, sid in enumerate(played)])
            if view
        ],
        # Every song still to come, in play order, numbered as it will be heard. Host only.
        "upcoming": [
            {"n": i + 1, **view}
            for i, view in ((i, song_view(sid)) for i, sid in enumerate(order) if i >= game.current_index)
            if view
        ],
        "teams": [{"id": team.id, "name": team.name, "ticket": number} for team, number in teams],
        "claims": [
            {"id": c.id, "team": name, "ticket": number, "status": c.status, "songs_played": c.songs_played, "detail": c.detail}
            for c, name, number in claims
        ],
        "winners": _winners(session, game),
        # Cards that would win this round right now, whether or not anyone has called bingo.
        "winning_cards": _winning_cards(session, game, current, teams, claims),
        "unmeasured": sum(1 for sid in set(order) if sid in songs and not is_measured(songs[sid])),
        "effects": available_effects(game.owner_id),
        "remote": remote or {"enabled": bool(game.remote_code), "code": game.remote_code, "url": "", "connected": 0},
    }


def console_online(hub: Hub, game: Game) -> bool:
    return hub.subscriber_count(game.id, HOST) > 0


def remote_info(hub: Hub, game: Game, join_url: str) -> dict:
    """What the host console shows about the phone remote (the code is for the host's eyes only)."""
    return {
        "enabled": bool(game.remote_code),
        "code": game.remote_code,
        "url": join_url.rsplit("/join/", 1)[0] + "/remote" if join_url else "",
        "connected": hub.subscriber_count(game.id, REMOTE),
    }


def remote_state(session: Session, game: Game, hub: Hub) -> dict:
    """The snapshot a phone starts from."""
    return remote_view(host_state(session, game, ""), console_online(hub, game))


def broadcast(hub: Hub, session: Session, game: Game, join_url: str) -> None:
    """Push fresh snapshots to everyone watching this game."""
    host = host_state(session, game, join_url, remote=remote_info(hub, game, join_url))
    hub.publish(game.id, PLAYERS, Event("state", public_state(session, game)))
    hub.publish(game.id, HOST, Event("state", host))
    hub.publish(game.id, REMOTE, Event("state", remote_view(host, console_online(hub, game))))
