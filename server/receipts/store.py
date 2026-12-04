"""Durable frame journal for the G1 capture path.

Each frame and its sequence metadata commit together in SQLite. This journal
is an interim recovery source; WAV export and a WebSocket gateway remain to do.
"""
import sqlite3
import json
import hashlib
import uuid
from pathlib import Path
from .audio import Frame
from .domain import SCHEMA as DOMAIN_SCHEMA
from .sharing import SCHEMA as SHARING_SCHEMA
from .summaries import SCHEMA as SUMMARY_SCHEMA
from . import jobs, telemetry, companion_core

_UNSPECIFIED = object()

class FrameStore:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, title TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('recording','stopped'))
            );
            CREATE TABLE IF NOT EXISTS frames (
                session_id TEXT NOT NULL REFERENCES sessions(id),
                channel INTEGER NOT NULL CHECK(channel IN (0,1)),
                sequence INTEGER NOT NULL, capture_ms INTEGER NOT NULL,
                pcm BLOB NOT NULL,
                PRIMARY KEY(session_id, channel, sequence)
            );
            CREATE INDEX IF NOT EXISTS frames_by_time ON frames(session_id,capture_ms DESC);
            CREATE TABLE IF NOT EXISTS transcript_coverage (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), state TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS speech_selection (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), requested_engine TEXT NOT NULL,
                actual_engine TEXT, cpu_fallback_enabled INTEGER NOT NULL, failures_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS speech_languages (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), selected TEXT NOT NULL,
                detected_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS speech_vocabulary (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), vocabulary TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meeting_highlights (
                id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                capture_ms INTEGER NOT NULL CHECK(capture_ms >= 0),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS notes_jobs (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), state TEXT NOT NULL,
                result_json TEXT, error TEXT
            );
            CREATE TABLE IF NOT EXISTS notes_diagnostics (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), result_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS intelligence_runs (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                version_id TEXT NOT NULL REFERENCES transcript_versions(id), metadata_json TEXT NOT NULL,
                diagnostics_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS lines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES sessions(id),
                channel INTEGER NOT NULL, t_start_ms INTEGER NOT NULL,
                t_end_ms INTEGER NOT NULL, text TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS live_lines_by_session ON lines(session_id,id);
            CREATE INDEX IF NOT EXISTS live_lines_by_time ON lines(session_id,t_start_ms DESC,id DESC);
            CREATE TABLE IF NOT EXISTS transcript_versions (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                source TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS revision_lines (
                id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES transcript_versions(id),
                channel INTEGER NOT NULL, t_start_ms INTEGER NOT NULL, t_end_ms INTEGER NOT NULL,
                text TEXT NOT NULL, speaker TEXT
            );
            CREATE TABLE IF NOT EXISTS transcript_selection (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), version_id TEXT NOT NULL REFERENCES transcript_versions(id)
            );
            CREATE TABLE IF NOT EXISTS transcript_lineage (
                version_id TEXT PRIMARY KEY REFERENCES transcript_versions(id),
                parent_version TEXT NOT NULL REFERENCES transcript_versions(id)
            );
            CREATE TABLE IF NOT EXISTS canonical_events (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                version_id TEXT NOT NULL REFERENCES transcript_versions(id),
                payload_json TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
                review_state TEXT NOT NULL DEFAULT 'unreviewed'
            );
            CREATE INDEX IF NOT EXISTS canonical_events_session ON canonical_events(session_id, version_id, active);
            CREATE TABLE IF NOT EXISTS refinement_jobs (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), state TEXT NOT NULL, error TEXT
            );
            CREATE TABLE IF NOT EXISTS diarization_jobs (
                session_id TEXT PRIMARY KEY REFERENCES sessions(id), state TEXT NOT NULL,
                input_version TEXT REFERENCES transcript_versions(id), output_version TEXT REFERENCES transcript_versions(id), error TEXT
            );
            CREATE TABLE IF NOT EXISTS speaker_label_mappings (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                input_version TEXT NOT NULL REFERENCES transcript_versions(id),
                output_version TEXT NOT NULL REFERENCES transcript_versions(id),
                original_label TEXT NOT NULL, display_name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)
        self.db.executescript(DOMAIN_SCHEMA)
        if 'speaker' not in {row[1] for row in self.db.execute('PRAGMA table_info(lines)')}:
            with self.db: self.db.execute('ALTER TABLE lines ADD COLUMN speaker TEXT')
        relationship_columns = {row[1] for row in self.db.execute('PRAGMA table_info(decision_relationships)')}
        if 'status' not in relationship_columns:
            with self.db:
                self.db.execute("ALTER TABLE decision_relationships ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
                self.db.execute('ALTER TABLE decision_relationships ADD COLUMN reversed_at TEXT')
                self.db.execute('DROP INDEX IF EXISTS decision_one_successor')
                self.db.execute("CREATE UNIQUE INDEX decision_one_successor ON decision_relationships(predecessor_id) WHERE status='active'")
        revision_columns = {row[1] for row in self.db.execute('PRAGMA table_info(domain_revisions)')}
        if 'source_kind' not in revision_columns:
            with self.db:
                self.db.execute("ALTER TABLE domain_revisions ADD COLUMN source_kind TEXT NOT NULL DEFAULT 'source_event'")
                self.db.execute("""UPDATE domain_revisions SET source_kind='manual'
                    WHERE revision>1 AND reason NOT LIKE 'Review %' AND event_id=(SELECT event_id FROM domain_entities WHERE id=entity_id)""")
        self.db.executescript(SHARING_SCHEMA)
        self.db.executescript(SUMMARY_SCHEMA)
        summary_columns = {row[1] for row in self.db.execute('PRAGMA table_info(summary_revisions)')}
        if 'source_reviews_json' not in summary_columns:
            with self.db:
                self.db.execute("ALTER TABLE summary_revisions ADD COLUMN source_reviews_json TEXT NOT NULL DEFAULT '{}'")
        jobs.install(self.db)
        self.db.executescript(telemetry.SCHEMA)
        self.db.executescript(companion_core.SCHEMA)
        companion_columns={row[1] for row in self.db.execute('PRAGMA table_info(meeting_participation)')}
        if 'last_heartbeat' not in companion_columns:
            with self.db: self.db.execute('ALTER TABLE meeting_participation ADD COLUMN last_heartbeat REAL')
        if 'external_ref' not in companion_columns:
            with self.db: self.db.execute('ALTER TABLE meeting_participation ADD COLUMN external_ref TEXT')
        columns = {row[1] for row in self.db.execute('PRAGMA table_info(sessions)')}
        with self.db:
            if 'created_at' not in columns:
                self.db.execute('ALTER TABLE sessions ADD COLUMN created_at TEXT')
            if 'archived' not in columns:
                self.db.execute('ALTER TABLE sessions ADD COLUMN archived INTEGER NOT NULL DEFAULT 0')

    def save_canonical_events(self, session, version, claims):
        """Replace this generation atomically; retain review only for identical evidence and content."""
        self.db.execute('UPDATE canonical_events SET active=0 WHERE session_id=?', (session,))
        for claim in claims:
            # A changed interpretation must never inherit approval from an older extraction.
            identity = json.dumps([session, version, claim['kind'], claim['text'], claim.get('status'),
                                   claim.get('owner'), claim.get('deadline'), claim.get('event'),
                                   claim['citations']], sort_keys=True, ensure_ascii=False)
            event_id = hashlib.sha256(identity.encode('utf-8')).hexdigest()
            claim['id'] = event_id
            self.db.execute("""INSERT INTO canonical_events(id,session_id,version_id,payload_json,active)
                VALUES (?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET payload_json=excluded.payload_json, active=1""",
                (event_id, session, version, json.dumps(claim, ensure_ascii=False)))

    def canonical_events(self, session, version):
        rows = self.db.execute('SELECT payload_json, review_state FROM canonical_events WHERE session_id=? AND version_id=? AND active=1 ORDER BY rowid', (session, version)).fetchall()
        result = []
        for payload, state in rows:
            claim = json.loads(payload)
            claim['human_review_status'] = state
            result.append(claim)
        # Upserts retain SQLite rowid from older runs, so rowid cannot express
        # event chronology. Order by immutable cited transcript positions.
        positions={row[0]: (row[1], row[2]) for row in self.db.execute(
            'SELECT id,t_start_ms,rowid FROM revision_lines WHERE version_id=?',(version,))}
        def evidence_order(claim):
            return min(((positions.get(c.get('line_id'),(float('inf'),float('inf'))),c.get('start_char',0))
                        for c in claim.get('citations',[])),default=((float('inf'),float('inf')),0))
        result.sort(key=evidence_order)
        return result

    def create_version(self, session: str, source: str, lines: list[dict], *, expected_selection=_UNSPECIFIED, speaker_mapping=None) -> str:
        version = str(uuid.uuid4())
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if expected_selection is not _UNSPECIFIED:
                selected=self.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
                if (selected[0] if selected else None) != expected_selection:
                    raise ValueError('Transcript changed while processing; retry with the current revision.')
            prior=self.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
            self.db.execute('INSERT INTO transcript_versions(id,session_id,source) VALUES (?,?,?)', (version, session, source))
            if prior:
                self.db.execute('INSERT INTO transcript_lineage(version_id,parent_version) VALUES (?,?)',(version,prior[0]))
            for line in lines:
                self.db.execute('INSERT INTO revision_lines VALUES (?,?,?,?,?,?,?)',
                    (uuid.uuid4().hex, version, line['channel'], line['start_ms'], line['end_ms'], line['text'], line.get('speaker')))
            self.db.execute('INSERT OR REPLACE INTO transcript_selection VALUES (?,?)', (session, version))
            if speaker_mapping is not None:
                self.db.execute('INSERT INTO speaker_label_mappings(id,session_id,input_version,output_version,original_label,display_name) VALUES (?,?,?,?,?,?)',
                    (uuid.uuid4().hex,session,expected_selection,version,speaker_mapping[0],speaker_mapping[1]))
            # Existing notes cite a different immutable transcript; require regeneration.
            self.db.execute("UPDATE notes_jobs SET state='stale', error='Transcript changed; regenerate notes.' WHERE session_id=?", (session,))
        return version

    def ensure_live_version(self, session: str) -> str | None:
        selected = self.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?', (session,)).fetchone()
        if selected:
            return selected[0]
        rows = self.db.execute('SELECT channel,t_start_ms,t_end_ms,text,speaker FROM lines WHERE session_id=? ORDER BY t_start_ms,id', (session,)).fetchall()
        if not rows:
            return None
        return self.create_version(session, 'live', [dict(channel=r[0], start_ms=r[1], end_ms=r[2], text=r[3], speaker=r[4]) for r in rows])

    def start(self, title: str, consent: bool) -> str:
        if not consent:
            raise ValueError("recording requires consent")
        session = str(uuid.uuid4())
        with self.db:
            self.db.execute("INSERT INTO sessions(id,title,state,created_at) VALUES (?, ?, 'recording', CURRENT_TIMESTAMP)", (session, title))
        return session

    def append(self, session: str, frame: Frame) -> int:
        with self.db:
            state = self.db.execute("SELECT state FROM sessions WHERE id=?", (session,)).fetchone()
            if state is None or state[0] != 'recording':
                raise ValueError("session is not recording")
            last = self.db.execute(
                "SELECT MAX(sequence) FROM frames WHERE session_id=? AND channel=?",
                (session, frame.channel),
            ).fetchone()[0]
            expected = 0 if last is None else last + 1
            if frame.sequence < expected:
                row = self.db.execute(
                    "SELECT capture_ms, pcm FROM frames WHERE session_id=? AND channel=? AND sequence=?",
                    (session, frame.channel, frame.sequence),
                ).fetchone()
                if row != (frame.capture_ms, frame.pcm):
                    raise ValueError("conflicting replay")
                return expected - 1
            if frame.sequence != expected:
                raise ValueError("sequence gap")
            self.db.execute("INSERT INTO frames VALUES (?, ?, ?, ?, ?)",
                            (session, frame.channel, frame.sequence, frame.capture_ms, frame.pcm))
        return frame.sequence

    def contains(self, session: str, frame: Frame) -> bool:
        return self.db.execute('SELECT 1 FROM frames WHERE session_id=? AND channel=? AND sequence=?',
                               (session, frame.channel, frame.sequence)).fetchone() is not None

    def journal_coverage(self, session):
        """Describe received frames only; unsent and unacknowledged audio is unknown."""
        channels={}
        for channel,sequence,start,length in self.db.execute('SELECT channel,sequence,capture_ms,length(pcm) FROM frames WHERE session_id=? ORDER BY channel,sequence',(session,)):
            info=channels.setdefault(channel,{'channel':channel,'frames':0,'last_sequence':None,'start_ms':start,'end_ms':0,'gap_count':0,'gaps':[],'overlap':False})
            end=start+length//32
            if info['frames'] and start>info['end_ms']+2:
                info['gap_count']+=1
                if len(info['gaps'])<100: info['gaps'].append({'start_ms':info['end_ms'],'end_ms':start})
            if info['frames'] and start<info['end_ms']-2: info['overlap']=True
            info['frames']+=1;info['last_sequence']=sequence;info['end_ms']=max(info['end_ms'],end)
        return list(channels.values())

    def stop(self, session: str) -> None:
        with self.db:
            changed = self.db.execute("UPDATE sessions SET state='stopped' WHERE id=? AND state='recording'", (session,))
            if changed.rowcount != 1:
                raise ValueError("session is not recording")

    def add_line(self, session: str, event: dict) -> int:
        with self.db:
            cursor = self.db.execute(
                'INSERT INTO lines(session_id,channel,t_start_ms,t_end_ms,text,speaker) VALUES (?,?,?,?,?,?)',
                (session, event['channel'], event['t_start_ms'], event['t_end_ms'], event['text'],event.get('speaker')))
            return cursor.lastrowid

    def close(self) -> None:
        self.db.close()
