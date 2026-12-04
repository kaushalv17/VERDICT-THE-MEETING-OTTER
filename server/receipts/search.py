"""Local full-text retrieval over current revisions and reviewed records."""
import re
import sqlite3

SCHEMA = "CREATE VIRTUAL TABLE IF NOT EXISTS workspace_search USING fts5(kind UNINDEXED, session_id UNINDEXED, source_id UNINDEXED, timestamp_ms UNINDEXED, content, tokenize='unicode61')"


def search(store, query):
    terms=re.findall(r'\w+',query,flags=re.UNICODE)[:12]
    if not terms: return []
    try:
        with store.db:
            store.db.execute(SCHEMA)
            # Rebuild in one transaction to reflect revisions and review state, including old databases.
            store.db.execute('DELETE FROM workspace_search')
            store.db.execute("INSERT INTO workspace_search(kind,session_id,source_id,timestamp_ms,content) SELECT 'meeting',id,id,NULL,title FROM sessions WHERE archived=0")
            store.db.execute("""INSERT INTO workspace_search(kind,session_id,source_id,timestamp_ms,content)
                SELECT 'transcript',s.session_id,l.id,l.t_start_ms,l.text FROM transcript_selection s
                JOIN revision_lines l ON l.version_id=s.version_id JOIN sessions m ON m.id=s.session_id WHERE m.archived=0""")
            store.db.execute("""INSERT INTO workspace_search(kind,session_id,source_id,timestamp_ms,content)
                SELECT e.kind,e.session_id,e.id,NULL,json_extract(e.state_json,'$.text') || ' ' ||
                  COALESCE(json_extract(e.state_json,'$.owner'),'') || ' ' || COALESCE(json_extract(e.state_json,'$.deadline'),'') || ' ' ||
                  COALESCE(json_extract(e.state_json,'$.status'),'') FROM domain_entities e
                JOIN transcript_selection s ON s.session_id=e.session_id AND s.version_id=e.version_id
                JOIN sessions m ON m.id=e.session_id JOIN canonical_events c ON c.id=e.event_id
                WHERE m.archived=0 AND c.active=1 AND json_extract(e.state_json,'$.review_state')='approved'
                AND NOT EXISTS (SELECT 1 FROM domain_revisions r JOIN canonical_events src ON src.id=r.event_id
                  LEFT JOIN transcript_selection selected ON selected.session_id=src.session_id
                  LEFT JOIN sessions source_meeting ON source_meeting.id=src.session_id
                  WHERE r.entity_id=e.id AND (src.active=0 OR src.version_id IS NOT selected.version_id OR source_meeting.archived!=0))""")
            match=' AND '.join('"'+term.replace('"','""')+'"' for term in terms)
            rows=store.db.execute("""SELECT w.kind,w.session_id,w.source_id,w.timestamp_ms,
                snippet(workspace_search,4,'[',']',' … ',18),s.title
                FROM workspace_search w JOIN sessions s ON s.id=w.session_id
                WHERE workspace_search MATCH ? ORDER BY rank LIMIT 50""",(match,)).fetchall()
        return [dict(zip(('kind','session_id','source_id','timestamp_ms','snippet','meeting_title'),r)) for r in rows]
    except sqlite3.OperationalError as exc:
        raise RuntimeError('Local full-text search is unavailable in this SQLite build.') from exc
