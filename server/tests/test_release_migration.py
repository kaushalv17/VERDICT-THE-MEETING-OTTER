import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore


def test_legacy_audio_journal_migration_is_additive_and_repeatable(tmp_path):
    path = tmp_path / 'legacy.db'
    with sqlite3.connect(path) as db:
        db.executescript('''
            CREATE TABLE sessions(id TEXT PRIMARY KEY, title TEXT NOT NULL, state TEXT NOT NULL);
            CREATE TABLE frames(session_id TEXT NOT NULL, channel INTEGER NOT NULL,
                sequence INTEGER NOT NULL, capture_ms INTEGER NOT NULL, pcm BLOB NOT NULL,
                PRIMARY KEY(session_id,channel,sequence));
            INSERT INTO sessions VALUES ('synthetic','Legacy fixture','stopped');
            INSERT INTO frames VALUES ('synthetic',0,0,0,X'01020304');
        ''')
    for _ in range(2):
        store = FrameStore(path)
        assert store.db.execute('SELECT title,state,archived FROM sessions WHERE id=?',('synthetic',)).fetchone() == ('Legacy fixture','stopped',0)
        assert store.db.execute('SELECT pcm FROM frames WHERE session_id=?',('synthetic',)).fetchone()[0] == b'\x01\x02\x03\x04'
        assert store.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='companion_participants'").fetchone()
        store.close()
