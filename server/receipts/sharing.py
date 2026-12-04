"""Scoped, immutable notes snapshots and a separate read-only sharing service."""
import hashlib
import html
import json
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from . import domain, summaries

SCHEMA = '''
CREATE TABLE IF NOT EXISTS share_tokens (
 id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, session_id TEXT NOT NULL REFERENCES sessions(id),
 version_id TEXT NOT NULL REFERENCES transcript_versions(id), snapshot_json TEXT NOT NULL,
 created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS share_tokens_session ON share_tokens(session_id);
'''


def make_snapshot(store, session_id, version_id, include_evidence=False):
    row=store.db.execute('SELECT s.title,v.created_at FROM sessions s JOIN transcript_versions v ON v.session_id=s.id WHERE s.id=? AND v.id=?',(session_id,version_id)).fetchone()
    if not row: raise LookupError('Meeting or transcript revision not found.')
    # Snapshot only approved, non-stale records for exactly the requested revision.
    items=[]
    for entity_id,kind,payload,event_id in store.db.execute('''SELECT e.id,e.kind,e.state_json,e.event_id FROM domain_entities e JOIN canonical_events c ON c.id=e.event_id
        WHERE e.session_id=? AND e.version_id=? AND c.active=1 AND NOT EXISTS
        (SELECT 1 FROM domain_revisions r JOIN canonical_events source ON source.id=r.event_id
         WHERE r.entity_id=e.id AND (source.session_id<>e.session_id OR source.version_id<>e.version_id OR source.active=0))
        ORDER BY e.created_at,e.id''',(session_id,version_id)):
        state=json.loads(payload)
        if state.get('review_state')!='approved': continue
        item={'kind':kind,'text':state['text'],'status':state['status'],'owner':state.get('owner'),'deadline':state.get('deadline'),'personal_acceptance':state.get('personal_acceptance'),'review':'Human reviewed; source interpretation may need reassessment.'}
        history=[]
        for payload_history, source_kind in store.db.execute('SELECT state_json,source_kind FROM domain_revisions WHERE entity_id=? ORDER BY revision',(entity_id,)):
            old=json.loads(payload_history)
            entry={key:old.get(key) for key in ('owner','deadline','status')}
            entry['source_kind']=source_kind
            if not history or entry!=history[-1]: history.append(entry)
        if len(history)>1: item['history']=history
        if include_evidence:
            source=domain.event_evidence(store,event_id)
            item['evidence']=[{'quote':c['quote'],'start_ms':c['start_ms']} for c in source['citations']] if source['citation_valid'] else []
            item['evidence_note']='Original candidate source; later manual changes may not be supported by this quotation.'
        items.append(item)
    summary=summaries.current(store,session_id,version_id)
    approved=summary and summary['review_state']=='approved' and not summary['stale']
    return {'title':row[0], 'transcript_revision':version_id, 'revision_created_at':row[1], 'summary':summary['text'] if approved else 'No approved summary is available.', 'summary_review':'Human approved' if approved else 'Unavailable', 'records':items}


def create(store, session_id, version_id, hours, include_evidence=False):
    if not 1 <= hours <= 720: raise ValueError('Expiry must be between 1 and 720 hours.')
    snapshot=make_snapshot(store,session_id,version_id,include_evidence)
    if not snapshot['records'] and snapshot['summary_review'] != 'Human approved':
        raise ValueError('Approve a summary or a record before creating a share.')
    token=secrets.token_urlsafe(32); token_hash=hashlib.sha256(token.encode('ascii')).hexdigest(); share_id=secrets.token_hex(16)
    now=datetime.now(timezone.utc); expiry=now+timedelta(hours=hours)
    with store.db:
        store.db.execute('INSERT INTO share_tokens(id,token_hash,session_id,version_id,snapshot_json,created_at,expires_at) VALUES (?,?,?,?,?,?,?)',(share_id,token_hash,session_id,version_id,json.dumps(snapshot,ensure_ascii=False),now.isoformat(),expiry.isoformat()))
    return {'id':share_id,'token':token,'expires_at':expiry.isoformat(),'version_id':version_id}


def read(db, token):
    if len(token)>128 or not token.isascii(): return None
    digest=hashlib.sha256(token.encode('ascii')).hexdigest()
    row=db.execute('SELECT snapshot_json,expires_at,revoked_at FROM share_tokens WHERE token_hash=?',(digest,)).fetchone()
    if not row or row[2] or datetime.fromisoformat(row[1]) <= datetime.now(timezone.utc): return None
    return json.loads(row[0])


def markdown(snapshot):
    lines=['# '+snapshot['title'],'', 'Transcript revision: '+snapshot['transcript_revision'], '', snapshot['summary'], '']
    for item in snapshot['records']:
        lines.append('- **'+item['kind'].title()+' ('+item['status']+')**: '+item['text'])
        if item.get('owner'): lines.append('  - Owner: '+item['owner'])
        if item.get('deadline'): lines.append('  - Deadline: '+item['deadline'])
        if item.get('personal_acceptance'): lines.append('  - Personal acceptance: '+item['personal_acceptance'])
        if item.get('evidence'): lines.append('  - '+item['evidence_note'])
        for source in item.get('evidence',[]): lines.append('  - Source at '+str(source['start_ms'])+' ms: '+source['quote'])
    return '\n'.join(lines)+'\n'


app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)


def _summary_html(value):
    # Render simple headings and lists as HTML; no user-provided markup is trusted.
    def inline(text):
        return re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html.escape(text))
    blocks=[]; in_list=False
    for raw in value.splitlines():
        line=raw.strip()
        if line.startswith('- '):
            if not in_list: blocks.append('<ul>'); in_list=True
            blocks.append('<li>'+inline(line[2:])+'</li>')
        else:
            if in_list: blocks.append('</ul>'); in_list=False
            if line.startswith('#'): blocks.append('<h3>'+inline(line.lstrip('#').strip())+'</h3>')
            elif line: blocks.append('<p>'+inline(line)+'</p>')
    if in_list: blocks.append('</ul>')
    return ''.join(blocks)


def render_snapshot(snapshot):
    esc=lambda value: html.escape(str(value or ''))
    body=['<h1>'+esc(snapshot.get('title'))+'</h1><p class="muted">Read-only snapshot · Reviewed records may require reassessment.</p>']
    body.append('<section><h2>Summary</h2>')
    if snapshot.get('summary_review') == 'Human approved': body.append(_summary_html(snapshot.get('summary','')))
    else: body.append('<p>No approved summary is available. Reviewed records are shown below when present.</p>')
    body.append('</section>')
    for kind,label in [('decision','Decisions'),('commitment','Commitments')]:
        records=[x for x in snapshot.get('records',[]) if x.get('kind')==kind]
        if not records: continue
        body.append('<section><h2>'+label+'</h2>')
        for item in records:
            body.append('<article><h3>'+esc(item.get('text'))+'</h3><p>Status: '+esc(item.get('status'))+'</p>')
            if kind=='commitment':
                body.append('<p>Owner: '+esc(item.get('owner') or 'Unspecified')+' · Deadline: '+esc(item.get('deadline') or 'Unspecified')+'</p>')
                if item.get('personal_acceptance'): body.append('<p>Personal acceptance: '+esc(item['personal_acceptance'])+'</p>')
            if item.get('history'):
                body.append('<h4>Reviewed history</h4><ul>')
                for entry in item['history']:
                    body.append('<li>Owner: '+esc(entry.get('owner') or 'Unspecified')+' · Deadline: '+esc(entry.get('deadline') or 'Unspecified')+' · Status: '+esc(entry.get('status'))+' · '+esc(entry.get('source_kind'))+'</li>')
                body.append('</ul>')
            if item.get('evidence'):
                body.append('<h4>Source quotations</h4><p>'+esc(item.get('evidence_note'))+'</p>')
                for source in item['evidence']: body.append('<blockquote>'+esc(source.get('quote'))+'</blockquote><p>Audio position: '+esc(source.get('start_ms'))+' ms</p>')
            body.append('</article>')
        body.append('</section>')
    return ''.join(body)

@app.middleware('http')
async def headers(request, call_next):
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Robots-Tag']='noindex, nofollow'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Content-Security-Policy']="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"
    return response

@app.get('/s/{token}', response_class=HTMLResponse)
async def shared_notes(token: str):
    db_path=Path(os.environ.get('VERDICT_DATA_DIR',Path(__file__).resolve().parents[2]/'data'))/'receipts.db'
    try:
        with closing(sqlite3.connect(db_path.resolve().as_uri()+'?mode=ro',uri=True)) as db: snapshot=read(db,token)
    except sqlite3.Error:
        raise HTTPException(503,'Sharing service unavailable.')
    if not snapshot: raise HTTPException(404,'Share unavailable.')
    body=render_snapshot(snapshot)
    return HTMLResponse('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>VERDICT shared notes</title><style>*{box-sizing:border-box}body{font:16px Inter,Arial,sans-serif;color:#242622;background:#fafaf7;margin:0;padding:28px}main{max-width:900px;margin:auto;background:#fff;border:1px solid #e3e4dd;border-radius:16px;padding:clamp(24px,5vw,56px)}header{display:flex;align-items:center;gap:12px;font-weight:600;letter-spacing:-.04em}.mark{background:#e9eddb;color:#59663b;border-radius:8px;padding:8px 12px}h1,h2,h3{font-family:Georgia,serif;font-weight:400;letter-spacing:-.03em}h1{font-size:clamp(2rem,4vw,2.8rem);margin-bottom:8px}p{color:#73766d}section{border-top:1px solid #e3e4dd;padding-top:12px;margin-top:24px}article{padding:12px 0;border-bottom:1px solid #e3e4dd;overflow-wrap:anywhere}blockquote{border-left:3px solid #a8b78a;margin:12px 0;padding-left:16px}p,li{line-height:1.6}.muted{color:#73766d}@media print{body{padding:0;background:white}main{padding:0;border:0}}</style></head><body><main><header><span class="mark">V</span> VERDICT</header>'+body+'</main></body></html>')
