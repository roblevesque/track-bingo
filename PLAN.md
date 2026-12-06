# Track Bingo: Project Plan

A web-based Music Bingo app, inspired by [asrashley/music-bingo](https://github.com/asrashley/music-bingo), built entirely in Python with **no Node.js or front-end build step**.

In Music Bingo, the numbers of normal bingo are replaced by songs. Players listen to short clips and mark the matching songs on their tickets.

---

## 1. Goals and Non-Goals

### Goals
- Host creates games from their own library of song clips
- Players join from any browser using a game code
- Live play: host plays clips, players mark tickets, claims are verified by the server
- Simple deployment: `uv sync` and run, or a single Docker container
- No Node.js, npm, bundlers or transpilers at any stage

### Non-Goals (for now)
- Streaming or licensing commercial music
- Large-scale hosting (thousands of concurrent games)

---

## 2. Technology Choices

| Layer | Choice | Rationale |
|---|---|---|
| Backend | FastAPI + Uvicorn | Same language as the original, so ticket logic is easy to port. Native SSE/WebSocket support. |
| Pages | Server-rendered Jinja2 templates | No SPA, no bundler. |
| Interactivity | Vanilla ES modules + `fetch` (htmx wasn't needed) | Browsers run ES modules directly, so nothing needs compiling. |
| Live updates | Server-Sent Events (SSE) | One-way server-to-player push is all bingo needs. Simpler than WebSockets. |
| Database | SQLite via SQLAlchemy / SQLModel | Single file, no DB server. |
| Printable tickets | reportlab (pure Python) | One numbered PDF of every ticket, Letter or A4, landscape (default) or portrait, 1 (default), 2 or 4 per page. Each game can carry its own footer line. |
| Tests | pytest | Unit tests for generator and checker. |

**Run it:**

```bash
uv sync
uv run uvicorn app.main:create_app --factory --reload
```

Or in Docker: `docker compose up --build`.

---

## 3. Features

### MVP
- [X] Host login (hashed passwords, session cookies)
- [X] Song library: upload clips (mp3/ogg), title, artist, theme tags, title ID3 tag modification
- [X] Selection of start point, and end point for each track
- [X] Game creation: pick songs, set number of tickets, generate tickets
- [X] Players join with game code and display name (no account)
- [X] Host console: play next clip, view played list, pause, skip
- [X] Player ticket view: tap to mark songs; claim line, two lines or full house
- [X] Server-side claim verification against the played list
- [X] PDF ticket export
- [X] In-browser clip trimming, so ffmpeg is not needed (delivered as non-destructive start/end markers with a preview; files are never re-encoded)
- [X] Progressive game play (Each time a player wins, host can set the winable patterns for use when checking the next ticket. For instance, First Round: 1 line, Second Round: Two or more lines, Third round: Full house)

### Later
- [X] Ticket branding via web interface
- [X] Remaining playlist visible from host console, not just next up (the "Now playing and coming up" list)
- [X] Related to above perhaps, but host console more completely and effectively using screen real estate (two columns on a wide screen)
- [X] Game import/export
- [X] Permissions model to allow some users to add more users, or deny others the abillity to create games (all accounts share one library, game list and branding; only a creator or an admin can delete)
- [X] Host triggerable sfx events (built-in thinking, win, lose and suspense sounds). For example, 'thinking' music while checking tickets, win and lose sfx. 
- [ ] Configurable sound effects: choose from an assortment, or upload your own
- [X] Pre and post game music playing (plays the host's whole library, shuffled; a commercial service was left out). Possibly from commercial service, or from pool of music already available. 
- [X] Host remote (pair a phone with a code; next song, pause, replay, skip, effects, bingo alert). Allow host to pause music, trigger events from mobile device

### From the host's feature requests

High priority (done)
- [X] Upload with tags (one tag list applied to every file in an upload)
- [X] Upload progress bar, with some pub humour while waiting
- [X] Song edit page shows time since the clip start (and time left)
- [X] Capturing one end of a clip fills in the other from a default clip length (global default, per-song opt-out)
- [X] "Tickets" renamed "Cards" in all visible text and URLs (old addresses redirect)
- [X] Console: now playing and coming up in one list with the current song highlighted, and a separate Played box

Medium priority (done)
- [X] "Select Shown" renamed "Select All"
- [X] Custom win shapes (L, T and so on), defined globally and ticked per round
- [X] Game name in card headers, possibly with variables such as `${GAME.NAME}` filled in safely
- [X] Playlist editable after the game is created
- [X] Optional "Start Game also starts the music" (on by default)
- [X] Background music excludes the current game's playlist

Low priority (done)
- [X] Inverse tag search (`!tag`) and a "no tags" search
- [X] QR code for the phone remote
- [X] Song fun facts and notes for the host screen and phone remote

Play order (done)
- [X] Freely rearrange the play order from the game page: the whole order before the start (Start keeps it), the songs
  still to come during a game (`POST /games/{id}/playlist/order`, `reorder_remaining` and `planned_order` in
  `app/services/playlist.py`, `app/static/play_order.js`)

Extra low (done)
- [X] Suggest clip sections (done by analysing the audio in the browser, `app/static/suggest.js`, since a title alone can't say where the chorus is)

---

## 4. Core Game Logic

- **Ticket:** a NxN grid (typically, 5x5 but host configurable) of a number songs drawn from the game's song pool (typically 30 to 75 songs, but leave amount up to host).
- **Ticket generator:** produces N unique tickets, balances how often each song appears, and rejects duplicates or near-duplicates.
    -   Near-Duplicate tickets are defined as tickets that share approximately 80% of the same song IDs, or the same set of songs in a different permutation.
    -   Implemented as: no two tickets hold the same set of songs, and where the pool allows, any two differ in at least a fifth of their squares. Small pools relax this step by step, and the host is warned whenever tickets end up closer than that.
- **Play order:** shuffled once when the game starts (or set by the host on the game page) and stored in the DB, so games are resumable and claims are verifiable. Allow reshuffle on the fly if host decides necessary
- **Claim checker:** a claim is valid if every song in the claimed row(s) is in the played prefix. Returns one of: `win`, `rejected` (with missing songs), `already_claimed`.
- **Win types:** chosen by the host per round and changeable at any time: rows, columns and/or diagonals, a configurable number of lines, or full house.

Build and unit-test the generator and checker first. They are the correctness core of the app.

---

## 5. Data Model

| Entity | Key fields |
|---|---|
| `User` (host) | username, password_hash, is_admin, can_create_games, is_active, must_change_password, token_version |
| `Song` | owner, stored file, title, artist, tags, duration, start_ms, end_ms, sha256, auto_fill |
| `Game` | owner, name, code, status, grid_size, play_order, current_index, current_round, series_id, run_number, remote_code, ticket_footer |
| `GameSong` | game, song (the song pool) |
| `Ticket` | game, ticket number, cells (song ids, row-major, N x N) |
| `Round` | game, number, name, mode (lines / full house), lines_required, rows, columns, diagonals |
| `Team` | game, name, ticket, marks (replaces `Player`; no accounts, remembered by a signed cookie) |
| `AppSetting` | key, value (site-wide settings; currently the default clip length) |
| `Claim` | game, team, round, status (win / rejected), songs played at the time, detail, timestamp |

---

## 6. Project Layout

```
music-bingo2/
├── app/
│   ├── main.py            # app factory, error pages
│   ├── config.py, db.py, models.py, security.py, deps.py, web.py
│   ├── backup.py          # python -m app.backup create|restore
│   ├── routes/            # auth, library, games, playlist_edit, shapes, run (host console), play (players),
│   │                      # remote, branding, users, transfer, planner, plans
│   ├── services/          # patterns, checker, ticket_gen, playlist, series, events (SSE hub), snapshots,
│   │                      # pdf, cardtext, clips, parsing, search, duplicates, merge, planner, plans, sheets, ...
│   ├── templates/         # Jinja pages
│   └── static/            # styles.css and plain ES modules; effects/ (built-in sound effect WAVs)
├── scripts/               # generate_effects.py (the first synthesised effects; kept for reference)
├── data/                  # bingo.db3, clips/, secret_key (gitignored)
├── tests/
├── pyproject.toml, uv.lock
├── Dockerfile, compose.yaml, .dockerignore
├── PLAN.md, DECISIONS.md
└── README.md
```

---

## 7. Real-Time and Audio Design

### Events
- Server keeps an in-memory pub/sub channel per game (fine for a single worker).
- Host actions (next song, claims, round changes) are normal POSTs. The server then broadcasts a full `state` snapshot over SSE, separately for players (no song titles) and for the host, plus a `ping` every 15 seconds.
- Clients that reconnect get the current snapshot straight away, and back off and retry if the server is unreachable.

### Audio modes

| Mode | How it works | Trade-offs |
|---|---|---|
| **In-room** | Only the host's browser plays audio. Players' phones show tickets. | Simplest. Matches pub-style music bingo. |
| **Remote** | Each player's browser plays the clip, started from a server timestamp. | Needs "Join audio" tap (autoplay policy). About 1 s drift. |

- Serve clips with HTTP range support so seeking and preloading work.
- Preload the next clip on the host to avoid gaps.

---

## 8. Roadmap

### Phase 1: Foundation
- [X] Project skeleton, config, dependencies
- [X] DB models and setup
- [X] Host login and sessions
- [X] Song library with upload

### Phase 2: Game Engine
- [X] Ticket generator with tests
- [X] Claim checker with tests
- [X] Game creation UI

### Phase 3: Play Loop
- [X] Player join flow
- [X] Player ticket view with marking
- [X] Host console
- [X] SSE event stream
- [X] Claim flow and verification

### Phase 4: Print and Polish
- [X] Printable tickets
- [X] Mobile-friendly CSS
- [X] Error handling and reconnect logic
- [X] Automaticly play next song after x seconds
- [X] Fade in / fade out song sections
- [X] Game restart / reuse (with new join code)

### Phase 5: Deploy
- [X] Dockerfile
- [X] README with setup instructions
- [X] Backup guidance for `data/`

### Phase 6: Extras
- [ ] Items from the "Later" list in section 3

Phases 1 to 3 produce a playable game. Each phase ends with something runnable or testable.

---

## 9. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Browser autoplay restrictions | Require an explicit "Start game" / "Join audio" button press. |
| Audio sync drift in remote mode | Accept about 1 s drift, or recommend in-room mode. |
| Single-process pub/sub limits scale | Fine for hundreds of players. Add Redis only if needed. |
| Music licensing | Host supplies their own clips. Keep clips short. Do not ship copyrighted audio. |
| Duplicate or unfair tickets | Generator enforces uniqueness and balance, covered by tests. |

---

## 10. Open Decisions (Answers in DECISIONS.md)

- [X] Primary audio mode: in-room, remote, or both?
- [X] FastAPI vs Flask? (FastAPI)
- [X] Do players need persistent accounts, or are game-code joins enough?
- [X] Which win types ship in the MVP?

Data model additions: `WinShape(name, size, cells)` global shapes; `Round.shapes_json` (a round's own copy of its shapes). Playlist edits go through `/games/{id}/playlist/*`.

Low-tier additions: `Song.fun_fact`; `app/services/qr.py` (dependency-free QR encoder, SVG output, served from `/games/{id}/run/remote-qr.svg`); `app/services/search.py` (`!tag`, `no:tags`).

### Playlist planner (from the host's idea)
- [X] Step 1: check a pasted or uploaded sheet against the library, with tags, usage counts, close matches, artist-only rows, tag-the-matches and a songs-to-get list/CSV (`/planner`, `app/services/planner.py`, `app/services/sheets.py`)
- [X] Step 2: saved plans that update as songs are uploaded, with "create game from this plan" (`Plan` model, `app/services/plans.py`, `app/routes/plans.py`, `plan.html`/`plans.html`; `plan_id` on `/library/upload`)
- [X] Step 3: warn about likely duplicates when uploading songs, plus a Find duplicates page (`app/services/duplicates.py`, `/library/duplicates`)

### Notes from the first real game (2026-11-25)
- [X] Checking a printed card shows the card with played squares crossed out, on the console and the phone remote (`app/services/card_check.py`, `card_view.js`, `/remote/{id}/check`)
- [X] Clip progress bar and time on the console and the phone remote (`/games/{id}/run/playback` relays the console's position; `Hub.playback`)
- [X] Played songs on the phone remote, folded by default
- [X] Even out clip volumes: measure each clip window's loudness in the browser (`loudness.js`, BS.1770), store it per song with the window it was measured for, apply the gain plus the host's nudge in the console through Web Audio with a limiter (`app/services/loudness.py`, `measure.js`, `/library/{id}/loudness`)
- [X] End the game automatically after the last clip (after the usual wait; Cancel or a last-song bingo keeps it open)
- [ ] Resume reportedly disappeared after a last-round win: not reproduced in the code, waiting on details from the host
- [ ] Volume control on the phone remote (only if evening out the volumes isn't enough)

### Notes from the second week (2026-12-02)
- [X] Run again open to accounts without *Can create games*
- [X] "Start music" instead of "Next song" until the first song plays (console and phone)
- [X] Reshuffle remaining from the phone remote (relayed to the console like the other buttons)
- [X] Cards that win the current round, called or not, on the console and the phone (`app/services/round_winners.py`)
- [X] Cards kept for online players: left out of the PDF, the only cards handed to online teams (`game.online_cards`, `app/services/card_ranges.py`)
- [X] Removed the unused `deploy/` scripts (the live install uses Docker Compose in Portainer)
- [X] Uploads get past Cloudflare's 100 MB request limit: songs go one file per request, game imports in 16 MB pieces (`app/services/chunked.py`, `app/static/uploads.js`)
- [X] Cancel for song uploads (and game imports): finished songs are kept, the one in flight is dropped, the page says what was added
- [X] Clip editor: **Fill in the end / start** buttons beside each *Use current position*, to work the other end out again from the typed time
- [X] Looser duplicate spotting (numbers as words or digits, a typo in a long title or an artist), also on Find duplicates and when a song is renamed
- [X] **Not duplicates** on Find duplicates, remembered per pair (`not_duplicate` table), with Undo

### Administration
- [X] Storage overview for administrators: data folder breakdown, free disk space, library facts (unused songs, exact duplicates, missing and leftover files) and per-game audio with what only that game uses (`/storage`, `app/services/storage.py`)
