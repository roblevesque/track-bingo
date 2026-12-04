"""Large files sent in pieces, so no single request outgrows a proxy's size limit (Cloudflare's free plan stops at 100 MB).

The page slices the file and sends the pieces in order; each is appended to a part file under `data/uploads/`. A piece
says where it starts, so a piece sent twice (a retry after a lost reply) is noticed rather than written twice. Part
files are named after the account and a random id from the page, and old ones are swept away. Plain file handling, no
web layer.
"""

import re
import time
from pathlib import Path
from typing import BinaryIO

UPLOAD_ID = re.compile(r"[0-9a-f]{16,64}")
CHUNK_BYTES = 16 * 1024 * 1024  # what the page sends: small enough to finish well inside a proxy's request timeout
CHUNK_LIMIT = 32 * 1024 * 1024  # the most the server accepts in one piece
STALE_SECONDS = 12 * 60 * 60  # part files untouched this long belong to abandoned uploads


class ChunkError(ValueError):
    """A piece that can't be accepted. The message is safe to show."""


class TotalTooLarge(ChunkError):
    """The whole file would be over the size limit."""


class WrongOffset(ChunkError):
    """The piece doesn't start where the part file ends (usually a retry of a piece that did arrive)."""

    def __init__(self, size: int):
        super().__init__("That piece doesn't follow on from the last one.")
        self.size = size


def part_path(folder: Path, user_id: int, upload_id: str) -> Path:
    if not UPLOAD_ID.fullmatch(upload_id):
        raise ChunkError("That upload isn't recognised. Start it again.")
    return folder / f"{user_id}-{upload_id}.part"


def current_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def append_chunk(path: Path, offset: int, total: int, chunk: BinaryIO, max_total: int) -> int:
    """Append `chunk` at `offset` of a file that will be `total` bytes long. Returns the new size.

    Raises WrongOffset if the part file isn't `offset` bytes long, and ChunkError if the piece is too big or would run
    past `total`, or `total` is over `max_total`. A piece that fails is cut back off, so the file is never half-written.
    """
    if total <= 0 or total > max_total:
        raise TotalTooLarge(f"That file is larger than the {max_total // (1024 * 1024)} MB limit.")
    size = current_size(path)
    if offset != size:
        raise WrongOffset(size)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as out:
        try:
            written = 0
            while block := chunk.read(1024 * 1024):
                written += len(block)
                if written > CHUNK_LIMIT or size + written > total:
                    raise ChunkError("That piece is larger than expected. Start the upload again.")
                out.write(block)
        except BaseException:
            out.truncate(size)
            raise
    return size + written


def sweep(folder: Path, max_age: float = STALE_SECONDS, now: float | None = None) -> int:
    """Delete part files nobody has added to for `max_age` seconds. Returns how many went."""
    now = time.time() if now is None else now
    removed = 0
    try:
        entries = list(folder.glob("*.part"))
    except OSError:
        return 0
    for entry in entries:
        try:
            if now - entry.stat().st_mtime > max_age:
                entry.unlink()
                removed += 1
        except OSError:
            pass
    return removed

