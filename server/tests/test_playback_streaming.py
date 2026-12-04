import sqlite3
import struct
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts import playback


@pytest.fixture
def audio_db(tmp_path):
    path = tmp_path / 'audio.db'
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE frames (session_id TEXT, channel INTEGER, sequence INTEGER, capture_ms INTEGER, pcm BLOB, PRIMARY KEY(session_id, channel, sequence))')
    db.executemany('INSERT INTO frames VALUES (?,?,?,?,?)', [
        ('s', 0, 0, 0, b'\x01\x00' * 16),
        ('s', 0, 1, 2, b'\x02\x00' * 16),
        ('s', 1, 0, 0, b'\x03\x00' * 16),
    ])
    db.commit()
    db.close()
    return path


def test_stream_moves_between_workers_and_closes_connections(audio_db, monkeypatch):
    real_connect = sqlite3.connect
    opened = []

    class Tracked(sqlite3.Connection):
        def close(self):
            opened.remove(self)
            super().close()

    def connect(*args, **kwargs):
        db = real_connect(*args, factory=Tracked, **kwargs)
        opened.append(db)
        return db

    monkeypatch.setattr(playback.sqlite3, 'connect', connect)
    stream = playback.wav_chunks(audio_db, 's', 0, 140)
    with ThreadPoolExecutor(max_workers=1) as a, ThreadPoolExecutor(max_workers=1) as b:
        header = a.submit(next, stream).result()
        first = a.submit(next, stream).result()
        gap = b.submit(next, stream).result()
        last = a.submit(next, stream).result()
        b.submit(stream.close).result()
    assert struct.unpack('<4sI4s4sIHHIIHH4sI', header)[6:11] == (1, 16000, 32000, 2, 16)
    assert first + gap + last == b'\x01\x00' * 16 + bytes(32) + b'\x02\x00' * 16
    assert not opened
    for _ in range(30):
        stream = playback.wav_chunks(audio_db, 's', 0, 140)
        next(stream)
        next(stream)
        stream.close()
        assert not opened


def test_channel_and_partial_generator_close(audio_db):
    stream = playback.wav_chunks(audio_db, 's', 1, 76)
    next(stream)
    assert next(stream) == b'\x03\x00' * 16
    stream.close()


def test_read_failure_still_closes_connection(tmp_path, monkeypatch):
    path = tmp_path / 'missing-table.db'
    sqlite3.connect(path).close()
    real_connect = sqlite3.connect
    closed = []
    class Tracked(sqlite3.Connection):
        def close(self):
            closed.append(True)
            super().close()
    monkeypatch.setattr(playback.sqlite3, 'connect', lambda *a, **kw: real_connect(*a, factory=Tracked, **kw))
    stream = playback.wav_chunks(path, 's', 0, 46)
    next(stream)
    with pytest.raises(sqlite3.OperationalError):
        next(stream)
    assert closed == [True]
