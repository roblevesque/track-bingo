# Changelog

The longer story behind each change. Commit messages stay short; the detail lives here.
Newest first. Earlier history is in `git log` and in PLAN.md.


## 2026-12-06

### Added
- **Not duplicates** on each group on *Find duplicates*: the songs in it are never suggested together again. The
  marked pairs are listed (folded) at the bottom of the page, each with **Undo**. Anyone can mark or undo; nothing
  is deleted. Stored in a new table, `not_duplicate`, created automatically. Deleting a song drops its pairs, and
  merging moves them to the kept song. *Merge all identical files* also leaves marked pairs alone.
- Renaming a song on its edit page so it looks like another song in the library now gives the duplicate warning.
- On a song's edit page, **Fill in the end** beside the start's *Use current position* and **Fill in the start**
  beside the end's. Each works the other end out again from the time typed in its box and the clip length,
  replacing what the other box holds, even a time you typed and even with *Fill in the other end automatically*
  ticked off. A blank start counts as the beginning and a blank end as the end of the track; an unreadable time
  or a missing clip length is pointed out on the box instead.

### Changed
- **Looser duplicate spotting**, for uploads, renames and *Find duplicates*:
  - Numbers written as words or digits count as the same ("10" = "ten", "1st" = "first").
  - Titles of 16 letters or more may differ by a typo or so (86% alike instead of 92%), so "Ten Thousand Fists in
    the Air" and "10 Thousand Fist in the Air" now match. Short titles stay strict.
  - *Find duplicates* used to group only exact matches (after ignoring capitals, brackets and so on); it now uses
    the same close matching as the upload warning, including a typo in the artist. It compares titles only between
    close artists, so a 3,000-song library takes about a tenth of a second.
  - A group that mixes identical files with a renamed copy is shown as *Looks like the same song* (it used to say
    *Same title and artist*), so *Merge all identical files* doesn't touch it.


## 2026-12-04

Cloudflare's free plan refuses any request over 100 MB, which broke big song uploads and game imports.

### Added
- **Cancel upload** on the Library and plan pages. A song still being sent is dropped (the server never gets it
  whole, so it isn't added); a song already sent is allowed to finish; nothing after it is sent. The page then
  reports what was added, plus how many files weren't uploaded. Leaving the page mid-upload asks first.
- **Cancel import** on the Games page: stops sending and deletes what arrived.

### Changed
- Song uploads go **one file per request** instead of all at once, so no request is bigger than one song
  (`MUSICBINGO_MAX_UPLOAD_MB`, 50 MB by default). The server keeps a tally in the session and
  `POST /library/upload/finish` turns it into the usual messages: one summary, not one per file. Files over the size
  limit are skipped before sending and named in the report. A file whose connection drops while it is still being
  sent is retried (up to three tries); one that drops after it was fully sent isn't, since it may have been added,
  and the report says to check the library. The form still works as before without JavaScript.
- Game imports go in **16 MB pieces** (`POST /games/import/chunk`, then `/games/import/finish`; `/games/import/discard`
  on cancel), collected in `data/uploads/` (`app/services/chunked.py`). Each piece says where it starts, so a
  piece resent after a lost reply is noticed rather than written twice, and the upload carries on from where the
  server is. Pieces of abandoned uploads are deleted after 12 hours. The old one-request import still works
  without JavaScript.
- The upload code moved from `app.js` to its own module, `uploads.js`.
- The Storage page counts `data/uploads/` under *Other files*.


## 2026-12-02

Notes from the second week of game nights.

### Added
- **Cards that win this round** on the console and the phone remote (folded there). It lists every card that has the
  current round's win with the songs played so far, called or not, with the online team holding it (or "paper"),
  the song that completed it, and whether bingo was called. **Show** opens the card in the card check. Worked out in
  `app/services/round_winners.py` and sent with each state update.
- **Cards kept for online players** on the game page (Cards section): card numbers or ranges such as `41-50`. They
  are left out of the PDF and show dashed in the card list. Once any are set, teams joining online only get one of
  them, and when they run out the next team is told to ask the host. The list can be changed at any time, even
  mid-game, and teams keep the cards they already have. It is copied by Run again, travels in game exports
  (`online_cards`; older files import without it), and online cards nobody holds are left out of *Cards that win
  this round*. New column `game.online_cards`, added automatically.
- **Reshuffle remaining** on the phone remote, the same as the console's button. It asks before shuffling, and the
  console carries it out like the other phone commands.

### Changed
- Until the first song has played, the console's and the phone remote's **Next song** button reads **Start music**
  (it matters when *Start game also plays the first song* is unticked, so the game starts silently).
- **Run again** is open to every account. Before, it needed *Can create games*, so a helper without that permission
  couldn't start next week's run of a finished game. Creating and importing new games still need the permission.

### Removed
- The `deploy/` scripts for a DigitalOcean droplet with a Cloudflare Tunnel (added 2026-12-01), and their README
  section. They were never used: the live install runs from a Docker Compose stack managed in Portainer.


## 2026-12-01

### Added
- `deploy/` for running on a DigitalOcean droplet behind a Cloudflare Tunnel. `compose.yaml` runs the app and
  `cloudflared` on a private network, with no public ports (loopback only for checks) and visitor addresses trusted
  only from `cloudflared`. `env.example` is the settings template, with game imports capped at 95 MB to fit
  Cloudflare's 100 MB upload limit. `setup-droplet.sh` prepares Ubuntu: Docker, unattended upgrades, an SSH-only
  firewall, swap, log limits, the `trackbingo` command and a nightly backup cron. `deploy.sh` sends a commit with
  `git archive`, backs up, rebuilds and waits for the app (an older commit rolls back), and `remote-update.sh` is its
  droplet-side half. `copy-data.sh` moves a local data folder over through a backup and restore. `backup.sh` makes
  the nightly backups and optionally copies them with rclone. `fetch-backup.sh` downloads the newest one. README has
  a new "Deploying to a DigitalOcean droplet" section.


## 2026-11-30

### Added
- **Storage** page for administrators (in the menu after Users). It shows the data folder's total size split into song
  clips, database, ticket logos and other files, and the free disk space, with a warning under 1 GB. The song library
  section counts songs in no game, exact duplicate copies, songs with a missing audio file, and leftover files in the
  clips folder. The games table lists each game's songs, audio size and the part only that game uses, plus cards and
  teams. A folded Technical details section gives the data folder path, each item's size (with unexpected items listed
  by name) and database row counts. The page is read-only.

Ad-hoc changes

### Changed
- Planner navbar link now defaults to listing plans

## 2026-11-28

Ad-hoc changes 

### Changed
- Default card count to 50 (was 30)

## 2026-11-25

Changes from the notes taken at the first real game night.

### Added
- **Checking a card shows the card.** *Check a printed card* on the console now draws the card under the verdict:
  played squares are crossed out with a thin green X, a winning line or shape is filled green (every square for a
  full house), and when the card doesn't win yet the squares on its closest route to a win get a dashed outline. The
  card stays on screen and is checked again as each song plays, until another card is checked. The check moved into
  `app/services/card_check.py` so the console and the phone share it; the response gained `size` and `squares`.
- **Check a card from the phone.** The phone remote has a folded *Check a card* section with a smaller version
  of the same card (titles only). It is read-only, so it works even while the console is closed
  (`POST /remote/{id}/check`, paired phones only).
- **Clip progress.** The console shows the current song above the buttons with a progress bar and the time into
  the clip window against its length. The phone remote shows the same bar under the song title. The console posts
  its position to `POST /games/{id}/run/playback` whenever the clip starts, pauses or jumps; the server passes it to
  the phones and keeps the latest one, so a phone that connects mid-clip catches up. Phones count on between reports.
- **Even out song volumes.** The game page has a *Volume levels* section: **Measure** has the browser download
  each of the game's songs, measure its clip window's loudness (`app/static/loudness.js`: ITU-R BS.1770 / EBU R128
  integrated loudness with K-weighting and gating; at 48 kHz its filters are exactly the standard's coefficients)
  and save it (`POST /library/{id}/loudness`). The console's new *Even out song volumes* setting (on by default)
  plays each measured clip at about -16 LUFS (at most 10 dB up or 20 dB down), through a Web Audio gain and a
  limiter; the fade in/out now goes through the same gain when Web Audio is running. A song's edit page shows its
  measurement, can measure that one clip, and has a *Volume adjustment* in dB (up to 12 either way). New `song`
  columns `loudness_db`, `loudness_for` (the clip window measured, so moving the start or end makes it out of
  date) and `volume_adjust_db`; the console snapshot gained each song's `gain_db` and an `unmeasured` count.
  Checked against ffmpeg's EBU R128 meter on test tones: the same to 0.1 LU.
- **The game ends itself after the last song.** When the last clip finishes, the console waits the usual
  *Wait (seconds) after each clip* and then ends the game (and starts background music if that's ticked), whether
  or not automatic next song is on. A valid bingo on the last song, or **Cancel**, keeps the game open.
- **Played songs on the phone.** A folded *Played so far* list on the remote, newest first. The phone's view
  gained `played` and the current song's `id`; it still gets nothing about songs after the next one.

### Fixed
- **Cancelling the automatic next song.** The countdown said "Press Pause to stop auto-play", but once a clip had
  ended the button read Resume and pressing it replayed past the clip's end, which started the countdown again.
  The countdown now has its own **Cancel** button.

## 2026-11-24

### Changed
- **Un-Ready clips are now color on game page** Like the library, clipped and unclipped songs are now highlighted for quicker recognition. 
- **Shape picker is a dropdown.** On the game page a round's custom shapes are chosen from a dropdown of checkboxes
  instead of a long list. When closed it names the ticked shapes (or how many, past three). It is a plain `<details>`
  element, so it works without JavaScript; `app.js` keeps the label up to date and closes it on Esc or a click outside
  (`details[data-multi-select]`, reusable elsewhere). The host console's *Change what counts as a win* form uses the
  same dropdown.
- *Change the meaning of 'ready'**  Ready in the game edit screen now means song has been clipped. Not ready means they haven't been clipped.
- **Printed card layout.** The header text is larger (22pt on a one-per-page card, 14pt on smaller ones). The card
  number drops the word "Card" and sits larger in a circle at the right of the header. The logo moves from the header
  to the bottom left, sized to the footer band (up to 50pt tall, or 30pt on smaller cards). The footer text is
  right-aligned on a band filled with the accent colour (no band without an accent). Its text is black, or white
  when the accent is too dark for black to read, using the same rule as the header. The Branding page
  preview and the game page footer preview follow the new look. Cards keep the same songs, so printed ones stay valid. 

### Fixed
- **Saved shapes showed unticked on the game page.** Matching a round's shapes to the saved ones compared the stored
  text of the squares ("0,2,6,8") character by character, so nothing ever matched. Saving such a round from the game
  page then sent it with no shapes. It now compares the squares properly (`matching_shape_ids`), with a test.
- **Card borders didn't print.** The grid on printed cards was drawn in the branding accent colour at 0.6pt, which
  a pale accent turns into a near-invisible line on a grayscale or toner-saving printer (it looked fine in the PDF).
  The grid now always prints in black: 1pt between squares and a 1.5pt frame round the whole grid. The accent colour
  still fills the header band. The Branding page preview shows black squares to match. Only the styling changed, so
  cards already printed stay valid.

## 2026-11-23

### Added
- **Play order on the game page.** A *Play order* list where songs are dragged by their handle (mouse or finger) or
  moved with the top/up/down buttons, then saved. Before the start, **Start game** keeps the saved order instead of
  shuffling (*Forget this order* goes back to the shuffle). During a game only the songs still to come can move, and
  the console updates on save. Each save carries the song count the page saw, so a stale page is refused rather than
  replaying or dropping a song. Shuffle, Undo changes and an unsaved-changes warning are on the page too.
  (`POST /games/{id}/playlist/order` and `/order/clear`, `reorder_remaining` and `planned_order` in
  `app/services/playlist.py`, `app/static/play_order.js`, `tests/test_play_order.py`.)
- `CLAUDE.md` with project notes for Claude Code.

### Changed
- README and PLAN brought up to date: four sound effects (Suspense), effects are now WAV files you replace rather
  than generate, the layout sections list the newer modules, Upgrading lists every additive column, Possible next
  steps lists only what is left, and the two console items already delivered are ticked.
- `scripts/generate_effects.py` is reference only: running it overwrites the current Thinking, Win and Lose sounds.
- Makefile defaults point at the real image name (`roblevesque/track-bingo`).
- Changed order and location of cards on host console.

### Removed
- `app/static/effects/backups/` (old WAVs that were unused but publicly served).
