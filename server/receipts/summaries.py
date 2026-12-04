"""Version-scoped, explicitly reviewed meeting summaries."""
import json
import uuid
from .reconciliation import propose

SCHEMA = '''
CREATE TABLE IF NOT EXISTS summary_revisions (
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
 version_id TEXT NOT NULL REFERENCES transcript_versions(id), revision INTEGER NOT NULL,
 text TEXT NOT NULL, source_events_json TEXT NOT NULL, review_state TEXT NOT NULL,
 source TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(session_id,version_id,revision)
);
CREATE INDEX IF NOT EXISTS summary_lookup ON summary_revisions(session_id,version_id,revision);
'''


def source_fingerprint(store, ids):
    result={}
    for event in ids:
        row=store.db.execute('SELECT review_state FROM canonical_events WHERE id=?',(event,)).fetchone()
        entities=store.db.execute('''SELECT DISTINCT e.id,e.revision FROM domain_entities e
            LEFT JOIN domain_revisions r ON r.entity_id=e.id WHERE e.event_id=? OR r.event_id=? ORDER BY e.id''',(event,event)).fetchall()
        result[event]={'review_state':row[0] if row else None,'entities':[list(item) for item in entities]}
    return result


def render(version,claims):
    groups={}; ids=[]
    for group in propose(claims,version):
        label = 'Decisions' if group['kind']=='decision' else 'Responsibilities'
        detail=[]
        if group['kind']=='decision':
            detail.append('confirmed in conversation' if group['status']=='confirmed' else 'proposed in conversation')
            detail.append('human review pending' if group['review_state']=='unreviewed' else 'reviewed source events')
        if group['owner']: detail.append('owner: '+group['owner'])
        if group['deadline']: detail.append('deadline: '+group['deadline'])
        if group['kind']=='commitment' and not group['deadline']: detail.append('deadline unspecified')
        if group['kind']=='commitment': detail.append('personal acceptance unverified')
        if len(group['events'])>1: detail.append('related events require confirmation')
        groups.setdefault(label,[]).append('- '+group['text']+(' ('+', '.join(detail)+')' if detail else ''))
        if group['kind']=='commitment':
            owners=group.get('owner_history',[])
            if len(owners)>1 and owners[0]['value'].casefold()!=owners[-1]['value'].casefold():
                groups.setdefault('Ownership changes',[]).append('- '+group['text']+': '+owners[0]['value']+' → '+owners[-1]['value']+' (suggested)')
            deadlines=group.get('deadline_history',[])
            if len(deadlines)>1 and deadlines[0]['value'].casefold()!=deadlines[-1]['value'].casefold():
                groups.setdefault('Deadline changes',[]).append('- '+group['text']+': '+deadlines[0]['value']+' → '+deadlines[-1]['value']+' (suggested)')
            if group.get('pending_ownership') or group.get('pending_deadline') or group.get('conflicts'):
                groups.setdefault('Outstanding issues',[]).append('- Review the pending change or conflicting evidence for '+group['text'])
        ids.extend(c['id'] for c in group['events'])
    sections={'context':'Meeting purpose and context','proposal':'Proposals','open_item':'Open issues','next_step':'Next meeting'}
    for claim in claims:
        label=sections.get(claim.get('kind')); event=claim.get('id')
        if not label or not event or not claim.get('citations'): continue
        line=claim.get('text','').strip()
        if not line: continue
        detail=[]
        if claim.get('status'): detail.append(str(claim['status']))
        if claim.get('owner'): detail.append('owner: '+str(claim['owner']))
        if claim.get('deadline'): detail.append('deadline: '+str(claim['deadline']))
        groups.setdefault(label,[]).append('- '+line+(' ('+', '.join(detail)+')' if detail else ''))
        ids.append(event)
    body=['Draft generated from transcript candidates and suggested relationships. Interpretations require human review.']
    order=['Meeting purpose and context','Decisions','Responsibilities','Ownership changes','Deadline changes','Outstanding issues','Proposals','Open issues','Next meeting']
    for heading in order:
        if heading in groups: body.extend(['',heading,*dict.fromkeys(groups[heading])])
    if not ids:
        # An empty extraction does not constitute a generated meeting summary.
        return None, []
    return '\n'.join(body), ids


def generate(store,session,version,claims):
    text, ids = render(version,claims)
    if not ids:
        rows=store.db.execute('SELECT t_start_ms,text FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id LIMIT 12',(version,)).fetchall()
        excerpts=[(start, value.strip()) for start,value in rows if value and value.strip()]
        if not excerpts:
            return None
        text=('Provisional extractive draft. Transcription may be incomplete or inaccurate. '
              'These excerpts are not verified interpretations; review the audio before approval.\n\nTranscript excerpts\n' +
              '\n'.join('- [%02d:%02d] %s' % (start//60000, (start//1000)%60, value) for start,value in excerpts))
    row=store.db.execute('SELECT COALESCE(MAX(revision),0) FROM summary_revisions WHERE session_id=? AND version_id=?',(session,version)).fetchone()
    revision=row[0]+1
    store.db.execute("INSERT INTO summary_revisions(id,session_id,version_id,revision,text,source_events_json,review_state,source) VALUES (?,?,?,?,?,?,'unreviewed','generated')",(uuid.uuid4().hex,session,version,revision,text,json.dumps(ids)))
    return revision


def current(store,session,version):
    row=store.db.execute('SELECT revision,text,source_events_json,review_state,source,created_at,source_reviews_json FROM summary_revisions WHERE session_id=? AND version_id=? ORDER BY revision DESC LIMIT 1',(session,version)).fetchone()
    if not row: return None
    ids=json.loads(row[2]); stale=any(not store.db.execute('SELECT 1 FROM canonical_events WHERE id=? AND session_id=? AND version_id=? AND active=1',(event,session,version)).fetchone() for event in ids)
    review_changed=False
    if row[3]=='approved':
        approved_states=json.loads(row[6]); current_states=source_fingerprint(store,ids)
        review_changed=approved_states!=current_states
    selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
    source_stale=stale or not selected or selected[0]!=version
    text=row[1]
    # Generated drafts are a view of the current reducer. Preserve the saved
    # revision and every human-edited/approved summary unchanged.
    if row[4]=='generated' and row[3]=='unreviewed' and not source_stale:
        rendered, rendered_ids=render(version,store.canonical_events(session,version))
        if rendered:
            text=rendered; ids=rendered_ids
    return {'revision':row[0],'text':text,'source_event_ids':ids,'review_state':row[3],'source':row[4],'created_at':row[5],'source_stale':source_stale,'review_changed':review_changed,'stale':source_stale or review_changed}


def edit(store,session,version,expected,text,approve):
    if not isinstance(text,str) or not text.strip() or len(text)>20000: raise ValueError('Summary must contain 1 to 20000 characters.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        existing=current(store,session,version)
        if not existing or existing['revision']!=expected or existing['source_stale']: raise RuntimeError('Summary changed or its source is stale; refresh first.')
        revision=expected+1
        states=source_fingerprint(store,existing['source_event_ids'])
        store.db.execute('INSERT INTO summary_revisions(id,session_id,version_id,revision,text,source_events_json,review_state,source,source_reviews_json) VALUES (?,?,?,?,?,?,?,?,?)',(uuid.uuid4().hex,session,version,revision,text.strip(),json.dumps(existing['source_event_ids']), 'approved' if approve else 'unreviewed','human_edited',json.dumps(states)))
    return revision
