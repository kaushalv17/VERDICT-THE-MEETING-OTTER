"""Durable processing attempts and an explicit post-recording pipeline."""
import uuid

SCHEMA = '''
CREATE TABLE IF NOT EXISTS processing_attempts (
 id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
 stage TEXT NOT NULL, input_version TEXT REFERENCES transcript_versions(id),
 output_version TEXT REFERENCES transcript_versions(id), state TEXT NOT NULL,
 error TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS processing_attempts_session ON processing_attempts(session_id,id DESC);
CREATE UNIQUE INDEX IF NOT EXISTS processing_attempt_active ON processing_attempts(session_id,stage) WHERE state IN ('queued','processing');
CREATE TABLE IF NOT EXISTS processing_pipelines (
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
 state TEXT NOT NULL, stage TEXT NOT NULL, input_version TEXT REFERENCES transcript_versions(id),
 output_version TEXT REFERENCES transcript_versions(id), auto_diarize INTEGER NOT NULL,
 error TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 started_at TEXT, finished_at TEXT, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_pipeline ON processing_pipelines(session_id) WHERE state IN ('queued','running');
CREATE TABLE IF NOT EXISTS processing_pipeline_steps (
 id INTEGER PRIMARY KEY, pipeline_id TEXT NOT NULL REFERENCES processing_pipelines(id),
 stage TEXT NOT NULL, state TEXT NOT NULL, input_version TEXT REFERENCES transcript_versions(id),
 output_version TEXT REFERENCES transcript_versions(id), detail TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS pipeline_steps_order ON processing_pipeline_steps(pipeline_id,id);
'''


def install(db):
    db.executescript(SCHEMA)
    # Existing job tables remain the orchestrator. Triggers persist each actual attempt
    # in the same transaction, including changes made by startup recovery.
    for table,stage in (('refinement_jobs','refinement'),('notes_jobs','intelligence'),('diarization_jobs','diarization')):
        for operation in ('INSERT','UPDATE'):
            db.executescript(f'''
            CREATE TRIGGER IF NOT EXISTS record_{stage}_{operation.lower()} AFTER {operation} ON {table}
            WHEN NEW.state IN ('queued','processing','ready','failed','unavailable')
            BEGIN
              INSERT INTO processing_attempts(session_id,stage,input_version,state,error)
              SELECT NEW.session_id,'{stage}',(SELECT version_id FROM transcript_selection WHERE session_id=NEW.session_id),NEW.state,NEW.error
              WHERE NOT EXISTS (SELECT 1 FROM processing_attempts WHERE session_id=NEW.session_id AND stage='{stage}' AND state IN ('queued','processing'));
              UPDATE processing_attempts SET state=NEW.state,error=NEW.error,updated_at=CURRENT_TIMESTAMP,
                input_version=CASE WHEN NEW.state='processing' THEN COALESCE(input_version,(SELECT version_id FROM transcript_selection WHERE session_id=NEW.session_id)) ELSE input_version END,
                output_version=CASE WHEN NEW.state='ready' AND '{stage}' IN ('refinement','diarization') THEN (SELECT version_id FROM transcript_selection WHERE session_id=NEW.session_id) ELSE output_version END
              WHERE id=(SELECT MAX(id) FROM processing_attempts WHERE session_id=NEW.session_id AND stage='{stage}' AND state IN ('queued','processing'));
            END;
            ''')


def history(db,session):
    rows=db.execute('SELECT id,stage,input_version,output_version,state,error,created_at,updated_at FROM processing_attempts WHERE session_id=? ORDER BY id DESC LIMIT 50',(session,))
    return [dict(zip(('id','stage','input_version','output_version','state','error','created_at','updated_at'),row)) for row in rows]


def queue_pipeline(db,session,auto_diarize=False):
    """Called in the caller's transaction; a second active request is rejected."""
    if db.execute("SELECT 1 FROM processing_pipelines WHERE session_id=? AND state IN ('queued','running')",(session,)).fetchone():
        raise ValueError('A processing pipeline is already active.')
    selected=db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
    version=selected[0] if selected else None
    pipeline=uuid.uuid4().hex
    db.execute("INSERT INTO processing_pipelines(id,session_id,state,stage,input_version,auto_diarize) VALUES (?,?,'queued','recording_finalized',?,?)",(pipeline,session,version,int(auto_diarize)))
    db.execute("INSERT INTO processing_pipeline_steps(pipeline_id,stage,state,detail) VALUES (?,'recording_finalized','completed','Recording saved; audio availability is checked separately.')",(pipeline,))
    return pipeline


def step(db,pipeline,stage,state,detail=None,input_version=None,output_version=None):
    if state not in ('running','completed','skipped','failed','blocked'): raise ValueError('Invalid processing step state.')
    terminal=state in ('failed','blocked') or (stage=='review' and state=='completed')
    overall=('review_required' if stage=='review' and state=='completed' else state if state in ('failed','blocked') else 'running')
    updated=db.execute("""UPDATE processing_pipelines SET state=?,stage=?,error=?,input_version=COALESCE(input_version,?),output_version=COALESCE(?,output_version),
        started_at=COALESCE(started_at,CURRENT_TIMESTAMP),updated_at=CURRENT_TIMESTAMP,
        finished_at=CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE finished_at END WHERE id=? AND state IN ('queued','running')""",
        (overall,stage,detail if state in ('failed','blocked') else None,input_version,output_version,int(terminal),pipeline))
    if updated.rowcount!=1: raise ValueError('Pipeline is no longer active.')
    db.execute('INSERT INTO processing_pipeline_steps(pipeline_id,stage,state,input_version,output_version,detail) VALUES (?,?,?,?,?,?)',(pipeline,stage,state,input_version,output_version,detail))


def pipeline(db,session):
    row=db.execute('SELECT id,state,stage,input_version,output_version,auto_diarize,error,created_at,started_at,finished_at FROM processing_pipelines WHERE session_id=? ORDER BY rowid DESC LIMIT 1',(session,)).fetchone()
    if not row:return None
    result=dict(zip(('id','state','stage','input_version','output_version','auto_diarize','error','created_at','started_at','finished_at'),row))
    result['steps']=[dict(zip(('stage','state','input_version','output_version','detail','created_at'),s)) for s in db.execute('SELECT stage,state,input_version,output_version,detail,created_at FROM processing_pipeline_steps WHERE pipeline_id=? ORDER BY id',(row[0],))]
    return result
