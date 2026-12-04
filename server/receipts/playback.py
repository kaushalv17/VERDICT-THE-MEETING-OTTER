"""Streaming WAV view over journaled PCM, including silence for capture gaps."""
import sqlite3
import struct
from contextlib import closing
from pathlib import Path


def audio_length(db: sqlite3.Connection, session: str, channel: int) -> int | None:
    end = db.execute('SELECT MAX(capture_ms * 16 + length(pcm) / 2) FROM frames WHERE session_id=? AND channel=?',
                     (session, channel)).fetchone()[0]
    return None if end is None else 44 + int(end) * 2


def _next_frame(path: Path, session: str, channel: int, sequence: int):
    # StreamingResponse can advance the iterator on different worker threads.
    # No SQLite object may survive an individual iteration.
    with closing(sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True)) as db:
        with closing(db.execute(
            'SELECT sequence, capture_ms, pcm FROM frames WHERE session_id=? AND channel=? AND sequence>? ORDER BY sequence LIMIT 1',
            (session, channel, sequence))) as cursor:
            return cursor.fetchone()


def wav_chunks(path: Path, session: str, channel: int, total: int):
    data_bytes = total - 44
    yield struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + data_bytes, b'WAVE', b'fmt ', 16,
                      1, 1, 16000, 32000, 2, 16, b'data', data_bytes)
    offset = 0
    sequence = -1
    while True:
        frame = _next_frame(path, session, channel, sequence)
        if frame is None:
            break
        sequence, capture_ms, pcm = frame
        if pcm:
            start = capture_ms * 32
            gap = max(0, start - offset)
            while gap:
                n = min(gap, 65536)
                yield bytes(n)
                gap -= n
                offset += n
            overlap = max(0, offset - start)
            part = pcm[overlap:]
            if part:
                yield part
                offset += len(part)


def slice_chunks(chunks, start: int, end: int):
    position = 0
    for chunk in chunks:
        stop = position + len(chunk)
        if stop > start and position <= end:
            yield chunk[max(0, start - position):min(len(chunk), end + 1 - position)]
        position = stop
        if position > end:
            break
