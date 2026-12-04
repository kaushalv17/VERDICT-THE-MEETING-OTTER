"""Bounded performance samples; values are durations, never transcript text."""
import math

SCHEMA='''
CREATE TABLE IF NOT EXISTS telemetry_samples (
 id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
 metric TEXT NOT NULL, value REAL NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS telemetry_by_metric ON telemetry_samples(metric,id);
'''
ALLOWED={'journal_ms','ack_round_trip_ms','audio_position_to_paint_opportunity_ms','partial_audio_position_to_paint_ms','final_audio_position_to_paint_ms','browser_receive_to_paint_opportunity_ms','worker_queue_ms','whisper_decode_ms','whisper_decode_rtf'}


def record(db,session,metric,value):
    if metric not in ALLOWED or isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=600000:
        raise ValueError('Invalid telemetry sample')
    db.execute('INSERT INTO telemetry_samples(session_id,metric,value) VALUES (?,?,?)',(session,metric,float(value)))
    db.execute('DELETE FROM telemetry_samples WHERE id NOT IN (SELECT id FROM telemetry_samples ORDER BY id DESC LIMIT 5000)')


def aggregates(db, session=None):
    result={}
    for metric in sorted(ALLOWED):
        values=sorted(row[0] for row in db.execute('SELECT value FROM telemetry_samples WHERE metric=? AND (? IS NULL OR session_id=?) ORDER BY id DESC LIMIT 1000',(metric,session,session)))
        if not values:
            result[metric]=None;continue
        n=len(values); median=(values[(n-1)//2]+values[n//2])/2
        result[metric]={'count':n,'median':round(median,2),'p95':round(values[math.ceil(n*.95)-1],2) if n>=20 else None,'max':round(values[-1],2)}
    return result
