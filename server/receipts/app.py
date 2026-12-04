"""Local recording gateway. Speech recognition is explicitly unavailable until configured."""
import json
import hashlib
import hmac
import ipaddress
import asyncio
import os
import queue
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit
import secrets
import time
import sys
from dataclasses import asdict
import httpx
import psutil
from .evidence import LineRevision
from .ollama_notes import MODEL, extract_v2 as extract, assemble_windows, reconcile, closure_audit, notes_admission
from . import intelligence

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, PlainTextResponse
from starlette.websockets import WebSocketState

from .audio import Frame
from .store import FrameStore
from . import domain, sharing, search, summaries, speaker_diarization, jobs, history, telemetry, answering, reconciliation, speech_selection, companion_core
from .meeting_bot.providers import validate_target
from pydantic import BaseModel, Field
from .asr_worker import ASRWorker
from .live_whisper import WhisperProcessWorker
from .deepgram_asr import DeepgramWorker, keyterms, translate
from .playback import audio_length, wav_chunks, slice_chunks

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / 'apps' / 'web'
FRONTEND = ROOT / 'apps' / 'frontend' / 'dist'
DATA = Path(os.environ.get('VERDICT_DATA_DIR', ROOT / 'data'))
DATA.mkdir(parents=True, exist_ok=True)
TOKEN = secrets.token_urlsafe(32)
HOSTS = {'localhost:8000', '127.0.0.1:8000'}
ORIGINS = {'http://localhost:8000', 'http://127.0.0.1:8000'}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
notes_lock = asyncio.Lock()
recording_active = False
active_session = None
active_worker = None
scheduled_sessions = set()


@app.on_event('startup')
async def recover_interrupted_jobs():
    store = FrameStore(DATA / 'receipts.db')
    try:
        with store.db:
            store.db.execute('UPDATE meeting_participation SET companion_enabled=0 WHERE companion_enabled=1')
            store.db.execute("UPDATE notes_jobs SET state='unavailable', error='Processing interrupted by service restart; retry.' WHERE state IN ('queued','processing')")
            store.db.execute("UPDATE refinement_jobs SET state='failed', error='Processing interrupted by service restart; retry.' WHERE state IN ('queued','processing')")
            store.db.execute("UPDATE diarization_jobs SET state='failed', error='Processing interrupted by service restart; retry.' WHERE state IN ('queued','processing')")
            # Older/crashed databases can retain an active attempt without a
            # corresponding job row. Release it for explicit revision-aware retry.
            store.db.execute("UPDATE processing_attempts SET state='failed',error='Processing interrupted by service restart; retry.',updated_at=CURRENT_TIMESTAMP WHERE state IN ('queued','processing')")
            store.db.execute("""INSERT INTO processing_pipeline_steps(pipeline_id,stage,state,detail)
                SELECT id,stage,'failed','Service restarted; explicit retry is required.' FROM processing_pipelines WHERE state IN ('queued','running')""")
            store.db.execute("""UPDATE processing_pipelines SET state='failed',error='Service restarted; explicit retry is required.',
                updated_at=CURRENT_TIMESTAMP,finished_at=CURRENT_TIMESTAMP WHERE state IN ('queued','running')""")
    finally:
        store.close()


@app.middleware('http')
async def security(request: Request, call_next):
    if request.headers.get('host') not in HOSTS:
        return JSONResponse({'error': 'invalid host'}, status_code=403)
    if request.method not in ('GET', 'HEAD') and request.headers.get('origin') not in ORIGINS:
        return JSONResponse({'error': 'invalid origin'}, status_code=403)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Content-Security-Policy'] = "default-src 'self'; connect-src 'self' ws://localhost:8000 ws://127.0.0.1:8000; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return response


@app.get('/api/bootstrap')
async def bootstrap():
    directory=ROOT/'models'/'speaker-diarization'
    response = JSONResponse({'token': TOKEN, 'transcription': 'pending', 'reason': 'Speech recognition is checked when recording starts.',
            'speaker_models_available':all((directory/name).is_file() for name in (speaker_diarization.SEGMENTATION,speaker_diarization.EMBEDDING))})
    # Native media requests cannot attach the admin header. This cookie is accepted
    # only by the read-only audio endpoint and only for same-origin browser fetches.
    response.set_cookie('verdict_audio', TOKEN, httponly=True, samesite='strict', path='/api/sessions/')
    return response

@app.get('/api/speech-status')
async def speech_status(request: Request):
    require_admin(request)
    return {'deepgram_configured': bool(os.environ.get('DEEPGRAM_API_KEY', '').strip()), 'model':'nova-3'}


@app.get('/')
async def index():
    return FileResponse(FRONTEND / 'index.html' if (FRONTEND / 'index.html').is_file() else WEB / 'index.html')


@app.get('/studio')
async def studio():
    return FileResponse(WEB / 'index.html')


@app.get('/app/assets/{filename}')
async def frontend_asset(filename: str):
    path = FRONTEND / 'assets' / filename
    if Path(filename).name != filename or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


@app.get('/assets/{filename}')
async def asset(filename: str):
    if filename not in {'studio.js', 'studio.css', 'library.js', 'audio-worklet.js', 'framing.mjs'}:
        raise HTTPException(404)
    return FileResponse(WEB / filename)


def require_admin(request: Request):
    if not secrets.compare_digest(request.headers.get('x-verdict-admin', ''), TOKEN):
        raise HTTPException(403)


def session_state(session_id, state):
    return 'interrupted' if state == 'recording' and session_id != active_session else state


class MeetingTarget(BaseModel):
    url: str = Field(min_length=1,max_length=2048)

class CompanionAccess(BaseModel):
    enabled: bool
    notice_confirmed: bool = False

class CompanionInvitation(BaseModel):
    name: str = Field(min_length=1,max_length=80)
    scope: str = 'from_entry'
    minutes: int = Field(default=60,ge=1,le=240)

class CompanionCheck(BaseModel):
    origin: str = Field(min_length=1,max_length=200)

@app.post('/api/meeting-target')
async def meeting_target(body: MeetingTarget, request: Request):
    require_admin(request)
    try: return validate_target(body.url)
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc

@app.post('/api/companion/check')
async def check_companion(body: CompanionCheck, request: Request):
    require_admin(request)
    try:
        parsed=urlsplit(body.origin)
        if parsed.scheme not in ('http','https') or parsed.username or parsed.password or parsed.path not in ('','/') or parsed.query or parsed.fragment or parsed.port!=8766: raise ValueError()
        host='127.0.0.1' if parsed.hostname=='localhost' else parsed.hostname
        address=ipaddress.ip_address(host)
        assigned={item.address for entries in psutil.net_if_addrs().values() for item in entries}
        if address.version!=4 or not (address.is_private or address.is_loopback) or str(address) not in assigned: raise ValueError()
    except (ValueError,TypeError): raise HTTPException(422,'Use an assigned local IPv4 companion address on port 8766.')
    try:
        async with httpx.AsyncClient(timeout=2,trust_env=False,follow_redirects=False) as client:
            response=await client.get(body.origin.rstrip('/')+'/companion/health')
            if response.status_code!=200 or response.json()!={'service':'verdict-companion'}: raise ValueError()
    except (httpx.HTTPError,ValueError): raise HTTPException(503,'Companion service unavailable or TLS verification failed.')
    return {'available':True,'origin':body.origin.rstrip('/')}

@app.post('/api/sessions/{session_id}/companion/access')
async def set_companion_access(session_id: str, body: CompanionAccess, request: Request):
    require_admin(request)
    if session_id!=active_session: raise HTTPException(409,'Meeting is not actively recording')
    if body.enabled and not body.notice_confirmed: raise HTTPException(422,'Confirm authorization and participant notice before enabling companion access')
    store=FrameStore(DATA/'receipts.db')
    try:
        with store.db:
            changed=store.db.execute('UPDATE meeting_participation SET companion_enabled=?,notice_confirmed=CASE WHEN ? THEN 1 ELSE notice_confirmed END,last_heartbeat=? WHERE session_id=?',(int(body.enabled),int(body.enabled),time.time(),session_id))
            if not changed.rowcount: raise HTTPException(409,'Meeting participation metadata is unavailable')
            if not body.enabled:
                store.db.execute('UPDATE companion_invitations SET revoked=1 WHERE session_id=?',(session_id,))
                store.db.execute('UPDATE companion_participants SET revoked=1 WHERE session_id=?',(session_id,))
        return {'enabled':body.enabled}
    finally: store.close()

@app.post('/api/sessions/{session_id}/companion/invitations')
async def create_companion_invite(session_id: str, body: CompanionInvitation, request: Request):
    require_admin(request)
    if session_id!=active_session: raise HTTPException(409,'Meeting is not actively recording')
    db=companion_core.connect(DATA/'receipts.db')
    try:
        try: token=companion_core.issue(db,session_id,body.name,body.scope,body.minutes)
        except ValueError as exc: raise HTTPException(422,str(exc)) from exc
        return {'token':token,'invitation_id':companion_core.digest(token),'scope':body.scope,'minutes':body.minutes}
    finally: db.close()

@app.get('/api/sessions/{session_id}/companion/invitations')
async def list_companion_invitations(session_id: str, request: Request):
    require_admin(request)
    db=companion_core.connect(DATA/'receipts.db')
    try:
        rows=db.execute('SELECT token_hash AS id,intended_name,scope,expires,redeemed,revoked FROM companion_invitations WHERE session_id=? ORDER BY rowid DESC LIMIT 32',(session_id,)).fetchall()
        return {'invitations':[dict(row) for row in rows]}
    finally: db.close()

@app.post('/api/sessions/{session_id}/companion/invitations/{invitation_id}/revoke')
async def revoke_companion_invitation(session_id: str, invitation_id: str, request: Request):
    require_admin(request)
    db=companion_core.connect(DATA/'receipts.db')
    try:
        with db:
            changed=db.execute('UPDATE companion_invitations SET revoked=1 WHERE token_hash=? AND session_id=?',(invitation_id,session_id))
        if not changed.rowcount: raise HTTPException(404)
        return {'revoked':True}
    finally: db.close()

@app.get('/api/sessions/{session_id}/companion/participants')
async def companion_participants(session_id: str, request: Request):
    require_admin(request)
    db=companion_core.connect(DATA/'receipts.db')
    try:
        rows=db.execute('SELECT p.id,p.display_name,p.scope,p.entered_at,p.expires FROM companion_participants p JOIN companion_invitations i ON i.token_hash=p.invitation_hash WHERE p.session_id=? AND p.revoked=0 AND i.revoked=0 AND p.expires>? ORDER BY p.entered_at',(session_id,time.time())).fetchall()
        return {'participants':[dict(row) for row in rows]}
    finally: db.close()

@app.post('/api/sessions/{session_id}/companion/participants/{participant_id}/revoke')
async def revoke_companion_participant(session_id: str, participant_id: str, request: Request):
    require_admin(request)
    db=companion_core.connect(DATA/'receipts.db')
    try:
        with db:
            changed=db.execute('UPDATE companion_participants SET revoked=1 WHERE id=? AND session_id=?',(participant_id,session_id))
        if not changed.rowcount: raise HTTPException(404)
        return {'revoked':True}
    finally: db.close()


class ReviewRequest(BaseModel):
    action: str
    expected_state: str
    correction: dict = Field(default_factory=dict)


class GroupReviewRequest(BaseModel):
    version_id: str
    selected_ids: list[str]
    rejected_ids: list[str] = Field(default_factory=list)
    state: dict

class GroupLinkRequest(BaseModel):
    version_id: str
    entity_id: str
    expected_revision: int = Field(ge=1)
    selected_ids: list[str]
    changes: dict = Field(default_factory=dict)

@app.post('/api/sessions/{session_id}/proposals/{proposal_id}/link')
async def link_proposal(session_id: str, proposal_id: str, body: GroupLinkRequest, request: Request):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try:
        return {'revision':reconciliation.link_group(store,session_id,body.version_id,proposal_id,body.entity_id,body.expected_revision,body.selected_ids,body.changes)}
    except domain.Conflict as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    finally: store.close()

class GroupRejectRequest(BaseModel):
    version_id: str
    event_ids: list[str]

@app.post('/api/sessions/{session_id}/proposals/{proposal_id}/reject')
async def reject_proposal(session_id: str, proposal_id: str, body: GroupRejectRequest, request: Request):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try: return {'rejected':reconciliation.reject_group(store,session_id,body.version_id,proposal_id,body.event_ids)}
    except domain.Conflict as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    finally: store.close()


@app.post('/api/sessions/{session_id}/proposals/{proposal_id}/approve')
async def approve_proposal(session_id: str, proposal_id: str, body: GroupReviewRequest, request: Request):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try:
        return {'entity_id':reconciliation.review_group(store,session_id,body.version_id,proposal_id,body.selected_ids,body.rejected_ids,body.state)}
    except domain.Conflict as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    finally: store.close()


class EntityRevisionRequest(BaseModel):
    expected_revision: int = Field(ge=1)
    changes: dict
    reason: str = Field(min_length=1, max_length=1000)


class ShareRequest(BaseModel):
    version_id: str = Field(min_length=1, max_length=100)
    hours: int = Field(default=24, ge=1, le=720)
    include_evidence: bool = False


class SummaryEdit(BaseModel):
    version_id: str
    expected_revision: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=20000)
    approve: bool = False


class CloudRefinementRequest(BaseModel):
    consent: bool = False
    version_id: str


@app.post('/api/sessions/{session_id}/deepgram-refine')
async def deepgram_refine(session_id: str, body: CloudRefinementRequest, request: Request):
    require_admin(request)
    if not body.consent: raise HTTPException(403,'Explicit consent to send this saved audio and vocabulary to Deepgram is required.')
    key=os.environ.get('DEEPGRAM_API_KEY','').strip()
    if not key: raise HTTPException(503,'Deepgram is not configured.')
    if recording_active or notes_lock.locked() or scheduled_sessions or (active_worker and active_worker.thread.is_alive()):
        raise HTTPException(409,'Wait for recording and processing to finish.')
    scheduled_sessions.add(session_id)
    store=FrameStore(DATA/'receipts.db')
    try:
        row=store.db.execute('SELECT state FROM sessions WHERE id=?',(session_id,)).fetchone()
        selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session_id,)).fetchone()
        if not row or row[0]!='stopped' or not selected or selected[0]!=body.version_id: raise HTTPException(409,'Meeting or selected revision changed; refresh first.')
        lang=store.db.execute('SELECT selected FROM speech_languages WHERE session_id=?',(session_id,)).fetchone()
        language=lang[0] if lang else 'en'
        if language not in ('en','en-IN','multi'): raise HTTPException(400,'Cloud refinement currently supports English or multilingual mode.')
        vocabulary=store.db.execute('SELECT vocabulary FROM speech_vocabulary WHERE session_id=?',(session_id,)).fetchone()
        params=[('model','nova-3'),('language','en-IN' if language=='en' else language),('smart_format','true'),('diarize_model','latest'),('mip_opt_out','true')]
        params.extend(('keyterm',term) for term in keyterms(vocabulary[0] if vocabulary else ''))
        channels=[r[0] for r in store.db.execute('SELECT DISTINCT channel FROM frames WHERE session_id=? ORDER BY channel',(session_id,))]
        sizes=[audio_length(store.db,session_id,ch) for ch in channels]
        if not channels or any(not n or n>32*1024*1024 for n in sizes): raise HTTPException(400,'Audio is unavailable or exceeds the 32 MiB per-channel cloud upload limit.')
        lines=[]
        async with httpx.AsyncClient(timeout=120,trust_env=False) as client:
            for channel,size in zip(channels,sizes):
                audio=await asyncio.to_thread(lambda: b''.join(wav_chunks(DATA/'receipts.db',session_id,channel,size)))
                response=await client.post('https://api.deepgram.com/v1/listen',params=params,headers={'Authorization':'Token '+key,'Content-Type':'audio/wav'},content=audio)
                if response.status_code!=200: raise HTTPException(502,f'Deepgram transcription failed (HTTP {response.status_code}); saved audio and transcript are unchanged.')
                data=response.json(); alternatives=data.get('results',{}).get('channels',[{}])[0].get('alternatives',[])
                if alternatives:
                    events,_=translate({'type':'Results','channel':{'alternatives':alternatives},'is_final':True},channel,0,-1)
                    lines.extend({'channel':channel,'start_ms':e['t_start_ms'],'end_ms':e['t_end_ms'],'text':e['text'],'speaker':e.get('speaker')} for e in events if e.get('text'))
        if not lines: raise HTTPException(422,'Deepgram returned no speech; the existing transcript is unchanged.')
        version=store.create_version(session_id,'deepgram-nova-3',sorted(lines,key=lambda x:(x['start_ms'],x['channel'])),expected_selection=body.version_id)
        return {'version_id':version,'source':'deepgram-nova-3','message':'New transcript selected; anonymous speakers and recognition require review.'}
    except httpx.HTTPError as exc:
        raise HTTPException(502,'Deepgram network request failed; saved audio and transcript are unchanged.') from exc
    except ValueError as exc:
        raise HTTPException(409,'Unable to create cloud transcript; refresh and retry.') from exc
    finally:
        store.close(); scheduled_sessions.discard(session_id)


@app.post('/api/sessions/{session_id}/summary')
async def edit_summary(session_id: str, body: SummaryEdit, request: Request):
    require_admin(request)
    store=FrameStore(DATA / 'receipts.db')
    try: return {'revision':summaries.edit(store,session_id,body.version_id,body.expected_revision,body.text,body.approve)}
    except RuntimeError as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    finally: store.close()


class MeetingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    archived: bool | None = None


class LinkRevisionRequest(BaseModel):
    entity_id: str
    expected_revision: int = Field(ge=1)
    value: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=1000)


class SupersessionRequest(BaseModel):
    successor_id: str
    expected_predecessor: int = Field(ge=1)
    expected_successor: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)


class CorrectionRequest(BaseModel):
    expected_revision: int = Field(ge=1)
    target_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)


class RelationshipReversalRequest(BaseModel):
    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)


@app.post('/api/entities/{entity_id}/supersession/reverse')
async def reverse_decision_relationship(entity_id: str, body: RelationshipReversalRequest, request: Request):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try: return {'revision':domain.reverse_supersession(store,entity_id,body.expected_revision,body.reason)}
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    except domain.Conflict as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    finally: store.close()


@app.get('/api/events/{event_id}/evidence')
async def event_evidence(event_id: str, request: Request):
    require_admin(request)
    store=FrameStore(DATA / 'receipts.db')
    try: return domain.event_evidence(store,event_id)
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    finally: store.close()


@app.get('/api/sessions/{session_id}/transcripts/{version_id}')
async def transcript_revision(session_id: str, version_id: str, request: Request):
    require_admin(request)
    store=FrameStore(DATA / 'receipts.db')
    try:
        if not store.db.execute('SELECT 1 FROM transcript_versions WHERE session_id=? AND id=?',(session_id,version_id)).fetchone(): raise HTTPException(404)
        rows=store.db.execute('SELECT id,channel,t_start_ms,t_end_ms,text,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id',(version_id,))
        return {'version_id':version_id,'lines':[dict(zip(('id','channel','start_ms','end_ms','text','speaker'),row)) for row in rows]}
    finally: store.close()


@app.post('/api/entities/{entity_id}/supersede')
async def supersede_decision(entity_id: str, body: SupersessionRequest, request: Request):
    require_admin(request)
    store=FrameStore(DATA / 'receipts.db')
    try: return {'revision':domain.supersede(store,entity_id,body.successor_id,body.expected_predecessor,body.expected_successor,body.reason)}
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    except domain.Conflict as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    finally: store.close()


@app.post('/api/entities/{entity_id}/corrections')
async def correct_commitment(entity_id: str, body: CorrectionRequest, request: Request):
    require_admin(request)
    store=FrameStore(DATA / 'receipts.db')
    try: return {'revision':domain.reverse_revision(store,entity_id,body.expected_revision,body.target_revision,body.reason)}
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    except domain.Conflict as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    finally: store.close()


@app.post('/api/sessions/{session_id}/events/{event_id}/link')
async def link_event(session_id: str, event_id: str, body: LinkRevisionRequest, request: Request):
    require_admin(request)
    store=FrameStore(DATA / 'receipts.db')
    try:
        return {'revision':domain.link_revision(store,session_id,event_id,body.entity_id,body.expected_revision,body.value,body.reason)}
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    except domain.Conflict as exc: raise HTTPException(409,str(exc)) from exc
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    finally: store.close()


@app.post('/api/sessions/{session_id}/manage')
async def manage_meeting(session_id: str, body: MeetingUpdate, request: Request):
    require_admin(request)
    if body.title is None and body.archived is None:
        raise HTTPException(422, 'No changes provided.')
    if body.title is not None and not body.title.strip():
        raise HTTPException(422, 'Title cannot be blank.')
    store=FrameStore(DATA / 'receipts.db')
    try:
        with store.db:
            row=store.db.execute('SELECT state FROM sessions WHERE id=?',(session_id,)).fetchone()
            if not row: raise HTTPException(404)
            if body.archived and row[0]=='recording': raise HTTPException(409,'Recording sessions cannot be archived.')
            if body.title is not None: store.db.execute('UPDATE sessions SET title=? WHERE id=?',(body.title.strip(),session_id))
            if body.archived is not None: store.db.execute('UPDATE sessions SET archived=? WHERE id=?',(int(body.archived),session_id))
        return {'updated':True}
    finally:
        store.close()


@app.get('/api/search')
async def search_workspace(request: Request, q: str = ''):
    require_admin(request)
    if len(q) > 200:
        raise HTTPException(422, 'Query is too long.')
    store = FrameStore(DATA / 'receipts.db')
    try:
        return {'results': search.search(store, q)}
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    finally:
        store.close()


@app.get('/api/lab')
async def engineering_lab(request: Request, session_id: str | None = None):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try:
        if session_id is not None and not store.db.execute('SELECT 1 FROM sessions WHERE id=?',(session_id,)).fetchone():
            raise HTTPException(404,'Session not found.')
        counts=store.db.execute('SELECT COUNT(*),COALESCE(SUM(length(pcm)),0) FROM frames WHERE (? IS NULL OR session_id=?)',(session_id,session_id)).fetchone()
        states=store.db.execute('SELECT id,title,state FROM sessions ORDER BY rowid DESC LIMIT 30').fetchall()
        history=store.db.execute('SELECT p.stage,p.state,p.created_at,p.updated_at,s.title FROM processing_attempts p JOIN sessions s ON s.id=p.session_id ORDER BY p.id DESC LIMIT 30').fetchall()
        runs=store.db.execute('SELECT r.metadata_json,s.title,r.created_at FROM intelligence_runs r JOIN sessions s ON s.id=r.session_id ORDER BY r.rowid DESC LIMIT 30').fetchall()
        engine=('whisper-cuda' if isinstance(active_worker,WhisperProcessWorker) else 'zipformer' if isinstance(active_worker,ASRWorker) else None) if active_worker else None
        return {'active_speech_engine':engine,'intelligence_model':MODEL,'recording_active':recording_active,
                'frames_stored':counts[0],'audio_bytes_stored':counts[1],
                'frames_acknowledged':None,'queue_depth':None,'partial_latency':None,'stabilization_latency':None,
                'vram':None,'residency':None,'telemetry':telemetry.aggregates(store.db,session_id),
                'sessions':[{'id':r[0],'title':r[1],'state':session_state(r[0],r[2])} for r in states],
                'jobs':[dict(zip(('stage','state','created_at','updated_at','meeting_title'),r)) for r in history],
                'intelligence_runs':[dict(json.loads(meta),meeting_title=title,created_at=created) for meta,title,created in runs]}
    finally: store.close()


@app.get('/api/history')
async def historical_sources(request: Request, q: str = ''):
    require_admin(request)
    if len(q)>200: raise HTTPException(422,'Question is too long.')
    store=FrameStore(DATA/'receipts.db')
    try: return history.retrieve(store,q)
    except RuntimeError as exc: raise HTTPException(503,str(exc)) from exc
    finally: store.close()


class HistoricalQuestion(BaseModel):
    question: str = Field(min_length=1,max_length=200)


@app.post('/api/history/answer')
async def answer_history(body: HistoricalQuestion, request: Request):
    require_admin(request)
    if not body.question.strip(): raise HTTPException(422,'A question is required.')
    store=FrameStore(DATA/'receipts.db')
    try:
        retrieval=history.retrieve(store,body.question)
        sources=answering.source_material(store,retrieval['results'])
    finally: store.close()
    if not sources: return {'status':'insufficient_evidence','excerpts':[],'fallback':retrieval['results']}
    if recording_active or notes_lock.locked() or scheduled_sessions or (active_worker and active_worker.thread.is_alive()):
        return {'status':'model_unavailable','reason':'Recording or processing is active.','excerpts':[],'fallback':retrieval['results']}
    try: notes_admission()
    except RuntimeError:
        return {'status':'model_unavailable','reason':'Local model admission denied.','excerpts':[],'fallback':retrieval['results']}
    async with notes_lock:
        client=httpx.AsyncClient(base_url='http://127.0.0.1:11434',timeout=120,trust_env=False)
        try:
            result=await answering.select_excerpts(body.question,sources,client,MODEL)
            result['fallback']=retrieval['results']
            return result
        except (httpx.HTTPError,ValueError,KeyError):
            return {'status':'model_unavailable','reason':'The local model response was unavailable or invalid.','excerpts':[],'fallback':retrieval['results']}
        finally:
            try: await client.post('/api/generate',json={'model':MODEL,'keep_alive':0})
            except httpx.HTTPError: pass
            await client.aclose()


@app.get('/api/dashboard')
async def dashboard_metrics(request: Request):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try:
        session_ids=[r[0] for r in store.db.execute('SELECT id FROM sessions WHERE archived=0')]
        known=set(session_ids)
        records=[r for r in domain.entities(store) if r['session_id'] in known and r['review_state']=='approved' and not r['stale']]
        reviews=store.db.execute("""SELECT COUNT(*) FROM canonical_events c JOIN sessions s ON s.id=c.session_id
            JOIN transcript_selection t ON t.session_id=c.session_id AND t.version_id=c.version_id
            JOIN notes_jobs n ON n.session_id=c.session_id AND n.state='ready'
            WHERE s.archived=0 AND c.active=1 AND c.review_state='unreviewed' AND json_extract(c.payload_json,'$.kind')!='context'""").fetchone()[0]
        issues=sum(len(domain.audit(store,s)['issues']) for s in session_ids)
        return {'meetings':len(session_ids),'decisions':sum(r['kind']=='decision' for r in records),
                'active_commitments':sum(r['kind']=='commitment' and r['status'] not in ('completed','cancelled','rejected') for r in records),
                'review_items':reviews,'closure_issues':issues}
    finally: store.close()


@app.post('/api/sessions/{session_id}/shares')
async def create_share(session_id: str, body: ShareRequest, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        return sharing.create(store, session_id, body.version_id, body.hours, body.include_evidence)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        store.close()


@app.get('/api/sessions/{session_id}/share-eligibility')
async def share_eligibility(session_id: str, version_id: str, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        snapshot = sharing.make_snapshot(store, session_id, version_id)
        return {'eligible': bool(snapshot['records'] or snapshot['summary_review'] == 'Human approved'),
                'reviewed_records': len(snapshot['records']), 'approved_summary': snapshot['summary_review'] == 'Human approved'}
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    finally:
        store.close()


@app.get('/api/sessions/{session_id}/shares')
async def list_shares(session_id: str, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        rows = store.db.execute('SELECT id,version_id,created_at,expires_at,revoked_at FROM share_tokens WHERE session_id=? ORDER BY created_at DESC', (session_id,))
        return {'shares':[dict(zip(('id','version_id','created_at','expires_at','revoked_at'),row)) for row in rows]}
    finally:
        store.close()


@app.post('/api/sessions/{session_id}/shares/{share_id}/revoke')
async def revoke_share(session_id: str, share_id: str, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        with store.db:
            result=store.db.execute("UPDATE share_tokens SET revoked_at=CURRENT_TIMESTAMP WHERE session_id=? AND id=? AND revoked_at IS NULL",(session_id,share_id))
        if not result.rowcount: raise HTTPException(404, 'Active share not found.')
        return {'revoked':True}
    finally:
        store.close()


@app.get('/api/sessions/{session_id}/export')
async def export_notes(session_id: str, version_id: str, request: Request, format: str = 'markdown'):
    require_admin(request)
    store=FrameStore(DATA / 'receipts.db')
    try:
        snapshot=sharing.make_snapshot(store,session_id,version_id)
        if format=='json': return JSONResponse(snapshot)
        if format!='markdown': raise HTTPException(422, 'Unsupported export format.')
        return PlainTextResponse(sharing.markdown(snapshot), media_type='text/markdown; charset=utf-8')
    except LookupError as exc:
        raise HTTPException(404,str(exc)) from exc
    finally:
        store.close()


@app.post('/api/sessions/{session_id}/events/{event_id}/review')
async def review_event(session_id: str, event_id: str, body: ReviewRequest, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        return {'state': domain.review(store, session_id, event_id, body.action, body.expected_state, body.correction)}
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except domain.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        store.close()


@app.get('/api/entities')
async def list_entities(request: Request, kind: str | None = None, session_id: str | None = None):
    require_admin(request)
    if kind not in (None, 'decision', 'commitment'):
        raise HTTPException(422, 'Invalid entity kind')
    store = FrameStore(DATA / 'receipts.db')
    try:
        return {'entities': domain.entities(store, kind, session_id)}
    finally:
        store.close()


@app.get('/api/sessions/{session_id}/closure')
async def meeting_closure(session_id: str, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        if not store.db.execute('SELECT 1 FROM sessions WHERE id=?',(session_id,)).fetchone():
            raise HTTPException(404)
        return domain.audit(store, session_id)
    finally:
        store.close()


@app.post('/api/entities/{entity_id}/revisions')
async def revise_entity(entity_id: str, body: EntityRevisionRequest, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        return {'revision': domain.revise(store, entity_id, body.expected_revision, body.changes, body.reason)}
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except domain.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        store.close()


@app.get('/api/sessions')
async def list_sessions(request: Request, archived: bool = False):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        rows = store.db.execute('''SELECT s.id,s.title,s.state,s.created_at,s.archived,
            (SELECT MAX(capture_ms + length(pcm)/32) FROM frames f WHERE f.session_id=s.id),
            (SELECT state FROM notes_jobs n WHERE n.session_id=s.id),
            (SELECT GROUP_CONCAT(channel) FROM (SELECT DISTINCT channel FROM frames f WHERE f.session_id=s.id ORDER BY channel)),
            (SELECT COUNT(*) FROM canonical_events c JOIN transcript_selection t ON t.session_id=c.session_id AND t.version_id=c.version_id
             WHERE c.session_id=s.id AND c.active=1 AND c.review_state='unreviewed' AND json_extract(c.payload_json,'$.kind')!='context')
            FROM sessions s WHERE s.archived=? ORDER BY s.rowid DESC LIMIT 100''',(int(archived),)).fetchall()
        return {'sessions': [{'id': row[0], 'title': row[1], 'state': session_state(row[0], row[2]), 'created_at':row[3], 'archived':bool(row[4]), 'duration_ms':row[5], 'notes_state':row[6],
                              'channels':[int(c) for c in row[7].split(',')] if row[7] else [],
                              'review_state': ('pending' if row[8] else 'no_pending') if row[6]=='ready' else 'unavailable'} for row in rows]}
    finally:
        store.close()


@app.get('/api/sessions/{session_id}')
async def session_detail(session_id: str, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        session = store.db.execute('SELECT id,title,state,created_at FROM sessions WHERE id=?', (session_id,)).fetchone()
        if not session:
            raise HTTPException(404)
        lines = store.db.execute('SELECT id,channel,t_start_ms,t_end_ms,text FROM lines WHERE session_id=? ORDER BY id', (session_id,)).fetchall()
        channels = [r[0] for r in store.db.execute('SELECT DISTINCT channel FROM frames WHERE session_id=? ORDER BY channel', (session_id,))]
        job = store.db.execute('SELECT state,result_json,error FROM notes_jobs WHERE session_id=?', (session_id,)).fetchone()
        coverage = store.db.execute('SELECT state FROM transcript_coverage WHERE session_id=?', (session_id,)).fetchone()
        version = store.ensure_live_version(session_id) if session[2] == 'stopped' else None
        revisions = store.db.execute('SELECT id,channel,t_start_ms,t_end_ms,text,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id', (version,)).fetchall() if version else []
        versions = store.db.execute('SELECT id,source,created_at FROM transcript_versions WHERE session_id=? ORDER BY rowid', (session_id,)).fetchall()
        refinement = store.db.execute('SELECT state,error FROM refinement_jobs WHERE session_id=?', (session_id,)).fetchone()
        notes = {'state': job[0], 'claims': [], 'error': job[2], 'validation_status': 'incomplete' if job[0] == 'ready' else 'failed' if job[0] == 'unavailable' else 'pending'} if job else {'state': 'not_started', 'claims': []}
        canonical = store.canonical_events(session_id, version) if version and job and job[0] == 'ready' else []
        if canonical:
            notes['claims'] = canonical
        notes['proposals'] = reconciliation.propose(notes['claims'],version) if version else []
        notes['review_queue'] = [c for c in notes['claims'] if c.get('human_review_status', 'unreviewed') == 'unreviewed' and c.get('kind') != 'context']
        operational=[c for c in notes['claims'] if c.get('kind')!='context']
        if notes['state']!='ready' or not operational:
            notes['review_state']='unavailable'
        elif all(c.get('human_review_status','unreviewed')=='unreviewed' for c in operational):
            notes['review_state']='pending'
        elif any(c.get('human_review_status','unreviewed')=='unreviewed' for c in operational):
            notes['review_state']='partially_completed'
        else:
            notes['review_state']='completed'
        notes['supported_claims'] = [c for c in notes['claims'] if c.get('verification', {}).get('outcome') == 'supported']
        audit = domain.audit(store, session_id)
        notes['closure_issues'] = audit['issues']
        notes['closure_state'] = audit['state']
        diarization=store.db.execute('SELECT state,error,output_version FROM diarization_jobs WHERE session_id=?',(session_id,)).fetchone()
        duration=store.db.execute('SELECT MAX(capture_ms + length(pcm)/32) FROM frames WHERE session_id=?',(session_id,)).fetchone()[0]
        highlights=[{'id':r[0],'capture_ms':r[1]} for r in store.db.execute('SELECT id,capture_ms FROM meeting_highlights WHERE session_id=? ORDER BY capture_ms,id',(session_id,))]
        speech=store.db.execute('SELECT requested_engine,actual_engine,cpu_fallback_enabled,failures_json FROM speech_selection WHERE session_id=?',(session_id,)).fetchone()
        language=store.db.execute('SELECT selected,detected_json FROM speech_languages WHERE session_id=?',(session_id,)).fetchone()
        participation=store.db.execute('SELECT provider,mode,admission_confirmed,notice_confirmed,companion_enabled,external_ref FROM meeting_participation WHERE session_id=?',(session_id,)).fetchone()
        return {'id': session[0], 'title': session[1], 'created_at':session[3], 'duration_ms':duration, 'state': session_state(session[0], session[2]), 'channels': channels, 'journal':store.journal_coverage(session_id), 'highlights':highlights, 'participation':dict(zip(('provider','mode','operator_admitted','notice_confirmed','companion_enabled','external_ref'),participation)) if participation else None, 'language':{'selected':language[0],'detected':json.loads(language[1])} if language else None, 'speech':{'requested':speech[0],'actual':speech[1],'cpu_fallback_enabled':bool(speech[2]),'failures':json.loads(speech[3])} if speech else None, 'notes': notes, 'summary': summaries.current(store,session_id,version) if version else None, 'diarization':{'state':diarization[0],'error':diarization[1],'version_id':diarization[2]} if diarization else {'state':'not_started'}, 'pipeline':jobs.pipeline(store.db,session_id), 'processing_attempts':jobs.history(store.db,session_id), 'transcript_coverage': coverage[0] if coverage else 'unknown',
                'version_id': version, 'versions': [{'id': r[0], 'source': r[1], 'created_at': r[2]} for r in versions],
                'refinement': {'state': refinement[0], 'error': refinement[1]} if refinement else {'state': 'not_started', 'error': None},
                'lines': [{'id': r[0], 'channel': r[1], 'start_ms': r[2], 'end_ms': r[3], 'text': r[4], 'speaker': r[5]} for r in revisions] if version else [{'id': f'L{r[0]}', 'channel': r[1], 'start_ms': r[2], 'end_ms': r[3], 'text': r[4]} for r in lines]}
    finally:
        store.close()


@app.post('/api/sessions/{session_id}/recover')
async def recover_session(session_id: str, request: Request):
    require_admin(request)
    if session_id == active_session:
        raise HTTPException(409, 'Recording is still active.')
    store = FrameStore(DATA / 'receipts.db')
    try:
        with store.db:
            changed = store.db.execute("UPDATE sessions SET state='stopped' WHERE id=? AND state='recording'", (session_id,))
            if changed.rowcount != 1:
                raise HTTPException(409, 'Session is not interrupted.')
            store.db.execute("INSERT OR REPLACE INTO transcript_coverage VALUES (?, 'incomplete')", (session_id,))
        return {'state': 'stopped', 'transcription': 'incomplete'}
    finally:
        store.close()


async def process_notes(session_id: str):
    global recording_active
    async with notes_lock:
        store = FrameStore(DATA / 'receipts.db')
        client = None
        started = time.monotonic()
        try:
            if recording_active or (active_worker and active_worker.thread.is_alive()):
                raise RuntimeError('Recording is active; retry after it stops.')
            coverage = store.db.execute('SELECT state FROM transcript_coverage WHERE session_id=?', (session_id,)).fetchone()
            selected_source = store.db.execute('''SELECT v.source, parent.source FROM transcript_selection s
                JOIN transcript_versions v ON v.id=s.version_id
                LEFT JOIN diarization_jobs d ON d.output_version=v.id AND d.session_id=s.session_id
                LEFT JOIN transcript_versions parent ON parent.id=d.input_version WHERE s.session_id=?''', (session_id,)).fetchone()
            refined_lineage=store.db.execute('''WITH RECURSIVE ancestry(id,depth) AS (
                SELECT version_id,0 FROM transcript_selection WHERE session_id=? UNION ALL
                SELECT l.parent_version,a.depth+1 FROM transcript_lineage l JOIN ancestry a ON l.version_id=a.id WHERE a.depth<100)
                SELECT 1 FROM ancestry JOIN transcript_versions v ON v.id=ancestry.id WHERE v.source='whisper-small' LIMIT 1''',(session_id,)).fetchone()
            refined = bool(refined_lineage or (selected_source and selected_source[0]=='speaker-diarization' and selected_source[1]=='whisper-small'))
            if (not coverage or coverage[0] != 'finished') and not refined:
                raise RuntimeError('Transcript coverage is incomplete or unknown; notes cannot be generated safely.')
            version = store.ensure_live_version(session_id)
            rows = store.db.execute('SELECT id,text,t_start_ms,t_end_ms,channel,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id', (version,)).fetchall()
            if not rows:
                raise RuntimeError('No finalized transcript is available for notes.')
            with store.db:
                store.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?, 'processing', NULL, NULL)", (session_id,))
            lines = [LineRevision(row[0], 1, row[1], row[2], row[3],row[4],row[5]) for row in rows]
            client = httpx.AsyncClient(base_url='http://127.0.0.1:11434', timeout=120, trust_env=False)
            diagnostics = []
            claims, metadata = await intelligence.run(lines, version, client=client, diagnostics=diagnostics, extractor=extract, window_builder=assemble_windows)
            with store.db:
                store.db.execute('INSERT OR REPLACE INTO notes_diagnostics VALUES (?,?)', (session_id, json.dumps(diagnostics, ensure_ascii=False)))
            with store.db:
                store.db.execute('BEGIN IMMEDIATE')
                selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session_id,)).fetchone()
                if not selected or selected[0]!=version:
                    raise RuntimeError('Transcript changed during intelligence generation; retry.')
                store.db.execute('INSERT INTO intelligence_runs(id,session_id,version_id,metadata_json,diagnostics_json) VALUES (?,?,?,?,?)',(metadata['run_id'],session_id,version,json.dumps(metadata),json.dumps(diagnostics,ensure_ascii=False)))
                store.save_canonical_events(session_id, version, claims)
                summaries.generate(store,session_id,version,claims)
                store.db.execute("UPDATE notes_jobs SET state='ready', result_json=?, error=NULL WHERE session_id=?", (json.dumps(claims, ensure_ascii=False), session_id))
        except Exception as exc:
            store.db.rollback()
            with store.db:
                if 'diagnostics' in locals():
                    store.db.execute('INSERT OR REPLACE INTO notes_diagnostics VALUES (?,?)', (session_id, json.dumps(diagnostics, ensure_ascii=False)))
                if 'lines' in locals() and 'version' in locals():
                    failed={'run_id':secrets.token_hex(16),'version_id':version,
                            'input_fingerprint':intelligence.fingerprint(lines),
                            'pipeline_version':intelligence.PIPELINE_VERSION,'execution_mode':'fresh_inference',
                            'model':MODEL,'outcome':'failed','error_type':type(exc).__name__,
                            'duration_seconds':time.monotonic()-started}
                    store.db.execute('INSERT INTO intelligence_runs(id,session_id,version_id,metadata_json,diagnostics_json) VALUES (?,?,?,?,?)',
                        (failed['run_id'],session_id,version,json.dumps(failed),json.dumps(locals().get('diagnostics',[]),ensure_ascii=False)))
                selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session_id,)).fetchone()
                same_version='version' not in locals() or (selected and selected[0]==version)
                if same_version:
                    store.db.execute("INSERT INTO notes_jobs VALUES (?, 'unavailable', NULL, ?) ON CONFLICT(session_id) DO UPDATE SET state='unavailable',result_json=NULL,error=excluded.error WHERE notes_jobs.state IN ('queued','processing')", (session_id, str(exc)[:300] or type(exc).__name__))
        finally:
            if client:
                try:
                    await client.post('/api/generate', json={'model': MODEL, 'keep_alive': 0})
                except httpx.HTTPError:
                    pass
                await client.aclose()
            store.close()


async def process_refinement(session_id: str, *, release_reservation: bool = True):
    try:
        async with notes_lock:
            store = FrameStore(DATA / 'receipts.db')
            try:
                with store.db:
                    store.db.execute("INSERT OR REPLACE INTO refinement_jobs VALUES (?, 'processing', NULL)", (session_id,))
                if recording_active or (active_worker and active_worker.thread.is_alive()):
                    raise RuntimeError('Recording or speech engine is still active; retry later.')
                input_version = store.ensure_live_version(session_id)
                label_rows=store.db.execute('SELECT channel,t_start_ms,t_end_ms,speaker FROM revision_lines WHERE version_id=? AND speaker IS NOT NULL AND trim(speaker)!=\'\'',(input_version,)).fetchall() if input_version else []
                labeled=[{'channel':r[0],'start_ms':r[1],'end_ms':r[2],'speaker':r[3]} for r in label_rows]
                model = ROOT / 'models' / 'faster-whisper-small'
                if not all((model / name).is_file() for name in ('model.bin', 'config.json', 'tokenizer.json')):
                    raise RuntimeError('Whisper Small model is not installed locally; see docs/ASR_BENCHMARK.md.')
                env = os.environ.copy()
                env['PYTHONPATH'] = str(ROOT / 'server')
                env['PYTHONIOENCODING'] = 'utf-8'
                cuda_dir = ROOT / 'runtime' / 'cuda12'
                env['VERDICT_CUDA_DLL_DIR'] = str(cuda_dir)
                env['PATH'] = str(cuda_dir) + os.pathsep + env.get('PATH', '')
                proc = await asyncio.create_subprocess_exec(sys.executable, '-m', 'receipts.refine_worker', str(DATA / 'receipts.db'), session_id, str(model), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
                try:
                    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=3600)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
                    raise RuntimeError('Refinement timed out; retry later.')
                except asyncio.CancelledError:
                    proc.kill()
                    await proc.wait()
                    raise
                if proc.returncode:
                    raise RuntimeError(stderr.decode('utf-8', errors='replace')[-500:])
                lines = json.loads(stdout)
                if labeled:
                    lines,issues=speaker_diarization.transfer_labels(labeled,lines)
                    if issues:
                        raise RuntimeError('Speaker labels need review before refinement: '+ ' '.join(issues))
                store.create_version(session_id, 'whisper-small', lines, expected_selection=input_version)
                with store.db:
                    store.db.execute("UPDATE refinement_jobs SET state='ready', error=NULL WHERE session_id=?", (session_id,))
            except Exception as exc:
                with store.db:
                    store.db.execute("INSERT OR REPLACE INTO refinement_jobs VALUES (?, 'failed', ?)", (session_id, str(exc)[:500] or type(exc).__name__))
            finally:
                store.close()
    finally:
        if release_reservation:
            scheduled_sessions.discard(session_id)


async def process_diarization(session_id: str, version_id: str, *, release_reservation: bool = True):
    try:
        async with notes_lock:
            store=FrameStore(DATA/'receipts.db')
            try:
                with store.db: store.db.execute("UPDATE diarization_jobs SET state='processing',error=NULL WHERE session_id=?",(session_id,))
                env=os.environ.copy(); env['PYTHONPATH']=str(ROOT/'server'); env['PYTHONIOENCODING']='utf-8'
                process=await asyncio.create_subprocess_exec(sys.executable,'-m','receipts.speaker_diarization',str(DATA/'receipts.db'),session_id,str(ROOT/'models'/'speaker-diarization'),stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,env=env)
                try: stdout,stderr=await asyncio.wait_for(process.communicate(),timeout=1800)
                except (asyncio.TimeoutError,asyncio.CancelledError):
                    process.kill(); await process.wait(); raise
                if process.returncode: raise RuntimeError(stderr.decode('utf-8',errors='replace')[-400:])
                turns=json.loads(stdout)
                selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session_id,)).fetchone()
                if not selected or selected[0]!=version_id: raise RuntimeError('Transcript changed during speaker analysis; retry.')
                rows=store.db.execute('SELECT channel,t_start_ms,t_end_ms,text,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id',(version_id,)).fetchall()
                lines=[dict(channel=r[0],start_ms=r[1],end_ms=r[2],text=r[3],speaker=r[4]) for r in rows]
                if not turns: raise RuntimeError('No speaker segments were detected; transcript is unchanged.')
                revised=speaker_diarization.annotate(lines,turns)
                if revised==lines: raise RuntimeError('No unambiguous speaker assignments were found; transcript is unchanged.')
                output=store.create_version(session_id,'speaker-diarization',revised,expected_selection=version_id)
                with store.db: store.db.execute("UPDATE diarization_jobs SET state='ready',output_version=?,error=NULL WHERE session_id=?",(output,session_id))
            except Exception as exc:
                with store.db: store.db.execute("UPDATE diarization_jobs SET state='failed',error=? WHERE session_id=?",(str(exc)[:400] or type(exc).__name__,session_id))
            finally: store.close()
    finally:
        if release_reservation: scheduled_sessions.discard(session_id)


@app.post('/api/sessions/{session_id}/diarize')
async def start_diarization(session_id: str, request: Request):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try:
        row=store.db.execute('SELECT state FROM sessions WHERE id=?',(session_id,)).fetchone()
        if not row: raise HTTPException(404)
        if row[0]!='stopped' or recording_active or notes_lock.locked() or scheduled_sessions or (active_worker and active_worker.thread.is_alive()): raise HTTPException(409,'Wait for recording or processing to finish.')
        version=store.ensure_live_version(session_id)
        if not version: raise HTTPException(409,'A transcript is required.')
        models=ROOT/'models'/'speaker-diarization'
        if not all((models/name).is_file() for name in (speaker_diarization.SEGMENTATION,speaker_diarization.EMBEDDING)):
            raise HTTPException(503,'Speaker models are not installed; see docs/DIARIZATION.md.')
        with store.db: store.db.execute("INSERT OR REPLACE INTO diarization_jobs VALUES (?, 'queued', ?, NULL, NULL)",(session_id,version))
        scheduled_sessions.add(session_id)
    finally: store.close()
    asyncio.create_task(process_diarization(session_id,version))
    return {'state':'queued'}


async def process_after_stop(session_id: str, worker):
    pipeline_id=None
    try:
        if worker is not None:
            await asyncio.to_thread(worker.thread.join, 15)
        store=FrameStore(DATA/'receipts.db')
        try:
            current=jobs.pipeline(store.db,session_id)
            if not current or current['state']!='queued':
                with store.db: pipeline_id=jobs.queue_pipeline(store.db,session_id,os.environ.get('VERDICT_AUTO_DIARIZE','').lower() in ('1','true','yes'))
                current=jobs.pipeline(store.db,session_id)
            else: pipeline_id=current['id']
            frames=store.db.execute('SELECT COUNT(*) FROM frames WHERE session_id=?',(session_id,)).fetchone()[0]
            coverage=store.db.execute('SELECT state FROM transcript_coverage WHERE session_id=?',(session_id,)).fetchone()
            version=store.ensure_live_version(session_id)
            speech=store.db.execute('SELECT actual_engine FROM speech_selection WHERE session_id=?',(session_id,)).fetchone()
            cloud_complete=bool(speech and speech[0]=='deepgram-nova-3' and coverage and coverage[0]=='finished' and version)
            with store.db:
                jobs.step(store.db,pipeline_id,'audio','completed' if frames else 'blocked',f'{frames} journaled frames available.' if frames else 'No recorded audio is available.',input_version=version)
                if frames:
                    jobs.step(store.db,pipeline_id,'live_transcript','completed' if coverage and coverage[0]=='finished' else 'skipped','Live transcript coverage: '+(coverage[0] if coverage else 'unknown'),input_version=version)
                    jobs.step(store.db,pipeline_id,'refinement','running',input_version=version)
            if not frames: return
        finally: store.close()
        if not cloud_complete:
            await process_refinement(session_id, release_reservation=False)
        store = FrameStore(DATA / 'receipts.db')
        try:
            state = store.db.execute('SELECT state,error FROM refinement_jobs WHERE session_id=?', (session_id,)).fetchone()
            selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session_id,)).fetchone()
            version=selected[0] if selected else None
            if cloud_complete:
                with store.db:
                    store.db.execute("UPDATE refinement_jobs SET state='skipped',error=NULL WHERE session_id=?",(session_id,))
                    jobs.step(store.db,pipeline_id,'refinement','skipped','Complete Deepgram live transcript retained; no automatic retranscription.',input_version=version,output_version=version)
            elif not state or state[0] != 'ready':
                coverage=store.db.execute('SELECT state FROM transcript_coverage WHERE session_id=?',(session_id,)).fetchone()
                has_lines=bool(version and store.db.execute('SELECT 1 FROM revision_lines WHERE version_id=? LIMIT 1',(version,)).fetchone())
                reason=state[1] if state and state[1] else 'Refinement did not complete.'
                if not coverage or coverage[0]!='finished' or not has_lines:
                    with store.db: jobs.step(store.db,pipeline_id,'refinement','blocked',reason,output_version=version)
                    return
                with store.db: jobs.step(store.db,pipeline_id,'refinement','skipped','Refinement unavailable; using the complete live transcript. '+reason,input_version=version,output_version=version)
            else:
                with store.db:
                    jobs.step(store.db,pipeline_id,'refinement','completed',output_version=version)
        finally:
            store.close()
        model_dir=ROOT/'models'/'speaker-diarization'
        if current['auto_diarize'] and all((model_dir/name).is_file() for name in (speaker_diarization.SEGMENTATION,speaker_diarization.EMBEDDING)):
            store=FrameStore(DATA/'receipts.db')
            try:
                with store.db:
                    jobs.step(store.db,pipeline_id,'diarization','running',input_version=version)
                    store.db.execute("INSERT OR REPLACE INTO diarization_jobs VALUES (?, 'queued', ?, NULL, NULL)",(session_id,version))
            finally: store.close()
            await process_diarization(session_id,version,release_reservation=False)
            store=FrameStore(DATA/'receipts.db')
            try:
                result=store.db.execute('SELECT state,error,output_version FROM diarization_jobs WHERE session_id=?',(session_id,)).fetchone()
                with store.db:
                    if result and result[0]=='ready':
                        version=result[2]; jobs.step(store.db,pipeline_id,'diarization','completed',output_version=version)
                    else: jobs.step(store.db,pipeline_id,'diarization','skipped','Optional speaker analysis failed: '+((result[1] or 'unknown error') if result else 'unknown error'),input_version=version)
            finally: store.close()
        else:
            store=FrameStore(DATA/'receipts.db')
            try:
                with store.db: jobs.step(store.db,pipeline_id,'diarization','skipped','Optional speaker analysis '+('models are unavailable.' if current['auto_diarize'] else 'is disabled.'),input_version=version)
            finally: store.close()
        store=FrameStore(DATA/'receipts.db')
        try:
            with store.db:
                jobs.step(store.db,pipeline_id,'intelligence','running',input_version=version)
                store.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?, 'queued', NULL, NULL)", (session_id,))
        finally: store.close()
        await process_notes(session_id)
        store=FrameStore(DATA/'receipts.db')
        try:
            state=store.db.execute('SELECT state,error FROM notes_jobs WHERE session_id=?',(session_id,)).fetchone()
            with store.db:
                if not state or state[0]!='ready': jobs.step(store.db,pipeline_id,'intelligence','blocked',state[1] if state else 'Intelligence generation did not complete.',input_version=version)
                else:
                    jobs.step(store.db,pipeline_id,'intelligence','completed',input_version=version,output_version=version)
                    summary = summaries.current(store,session_id,version)
                    summary_available=bool(summary and not summary['source_stale'])
                    jobs.step(store.db,pipeline_id,'evidence_and_summary','completed' if summary_available else 'skipped','Candidate citations resolved; interpretations require review.' if summary_available else 'No current summary is available for this transcript revision.',input_version=version,output_version=version if summary_available else None)
                    jobs.step(store.db,pipeline_id,'review','completed','Generated intelligence requires human review.',output_version=version)
        finally: store.close()
    except Exception as exc:
        if pipeline_id:
            store=FrameStore(DATA/'receipts.db')
            try:
                with store.db: jobs.step(store.db,pipeline_id,'processing','failed',str(exc)[:400] or type(exc).__name__)
            finally: store.close()
    finally:
        scheduled_sessions.discard(session_id)


@app.post('/api/sessions/{session_id}/pipeline/retry')
async def retry_pipeline(session_id: str, request: Request):
    require_admin(request)
    store=FrameStore(DATA/'receipts.db')
    try:
        row=store.db.execute('SELECT state FROM sessions WHERE id=?',(session_id,)).fetchone()
        if not row: raise HTTPException(404)
        if row[0]!='stopped' or recording_active or notes_lock.locked() or scheduled_sessions or (active_worker and active_worker.thread.is_alive()): raise HTTPException(409,'Wait for recording or processing to finish.')
        try:
            with store.db:
                previous=jobs.pipeline(store.db,session_id)
                pipeline=jobs.queue_pipeline(store.db,session_id,bool(previous['auto_diarize']) if previous else os.environ.get('VERDICT_AUTO_DIARIZE','').lower() in ('1','true','yes'))
                store.db.execute("INSERT OR REPLACE INTO refinement_jobs VALUES (?, 'queued', NULL)",(session_id,))
        except (ValueError,sqlite3.IntegrityError) as exc: raise HTTPException(409,'A processing pipeline is already active.') from exc
        scheduled_sessions.add(session_id)
    finally: store.close()
    asyncio.create_task(process_after_stop(session_id,None))
    return {'id':pipeline,'state':'queued'}


@app.post('/api/sessions/{session_id}/refine')
async def start_refinement(session_id: str, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        row = store.db.execute('SELECT state FROM sessions WHERE id=?', (session_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        if row[0] != 'stopped' or recording_active or notes_lock.locked() or scheduled_sessions or (active_worker and active_worker.thread.is_alive()):
            raise HTTPException(409, 'Wait for recording or processing to finish')
        scheduled_sessions.add(session_id)
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO refinement_jobs VALUES (?, 'queued', NULL)", (session_id,))
    finally:
        store.close()
    asyncio.create_task(process_refinement(session_id))
    return {'state': 'queued'}


@app.post('/api/sessions/{session_id}/transcript')
async def edit_transcript(session_id: str, request: Request):
    require_admin(request)
    if recording_active or notes_lock.locked() or scheduled_sessions:
        raise HTTPException(409, 'Wait for processing to finish')
    data = await request.json()
    if not isinstance(data, dict) or not isinstance(data.get('line_id'), str) or not isinstance(data.get('text'), str) or not data['text'].strip() or len(data['text']) > 3000 or not isinstance(data.get('speaker', ''), str) or len(data.get('speaker', '')) > 100:
        raise HTTPException(400, 'Invalid correction')
    store = FrameStore(DATA / 'receipts.db')
    try:
        row = store.db.execute('SELECT state FROM sessions WHERE id=?', (session_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        if row[0] != 'stopped':
            raise HTTPException(409)
        version = store.ensure_live_version(session_id)
        rows = store.db.execute('SELECT id,channel,t_start_ms,t_end_ms,text,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id', (version,)).fetchall()
        if not any(r[0] == data['line_id'] for r in rows):
            raise HTTPException(409, 'Line is no longer current; refresh and retry')
        lines = [dict(channel=r[1], start_ms=r[2], end_ms=r[3], text=data['text'].strip() if r[0] == data['line_id'] else r[4], speaker=data.get('speaker', '').strip() if r[0] == data['line_id'] else r[5]) for r in rows]
        return {'version_id': store.create_version(session_id, 'manual', lines)}
    finally:
        store.close()


class SpeakerRename(BaseModel):
    version_id: str = Field(min_length=1, max_length=100)
    original_label: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=100)


@app.post('/api/sessions/{session_id}/speakers/rename')
async def rename_speaker(session_id: str, body: SpeakerRename, request: Request):
    require_admin(request)
    if recording_active or notes_lock.locked() or scheduled_sessions: raise HTTPException(409,'Wait for processing to finish.')
    label=body.original_label.strip(); name=body.display_name.strip()
    if not label or not name: raise HTTPException(422,'Speaker labels cannot be blank.')
    store=FrameStore(DATA/'receipts.db')
    try:
        selected=store.db.execute('SELECT v.id FROM transcript_selection s JOIN transcript_versions v ON v.id=s.version_id WHERE s.session_id=? AND v.session_id=?',(session_id,session_id)).fetchone()
        if not selected or selected[0]!=body.version_id: raise HTTPException(409,'Transcript changed; refresh before renaming.')
        rows=store.db.execute('SELECT channel,t_start_ms,t_end_ms,text,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id',(body.version_id,)).fetchall()
        if not any(r[4]==label for r in rows): raise HTTPException(404,'Speaker label not found in this revision.')
        lines=[dict(channel=r[0],start_ms=r[1],end_ms=r[2],text=r[3],speaker=name if r[4]==label else r[4]) for r in rows]
        try: version=store.create_version(session_id,'speaker-rename',lines,expected_selection=body.version_id,speaker_mapping=(label,name))
        except ValueError as exc: raise HTTPException(409,str(exc)) from exc
        return {'version_id':version}
    finally: store.close()


@app.post('/api/sessions/{session_id}/transcript/select')
async def select_transcript(session_id: str, request: Request):
    require_admin(request)
    if recording_active or notes_lock.locked() or scheduled_sessions:
        raise HTTPException(409, 'Wait for processing to finish')
    data = await request.json()
    version = data.get('version_id') if isinstance(data, dict) else None
    store = FrameStore(DATA / 'receipts.db')
    try:
        if not store.db.execute('SELECT 1 FROM transcript_versions WHERE id=? AND session_id=?', (version, session_id)).fetchone():
            raise HTTPException(404)
        with store.db:
            store.db.execute('INSERT OR REPLACE INTO transcript_selection VALUES (?,?)', (session_id, version))
            store.db.execute("UPDATE notes_jobs SET state='stale', error='Transcript selection changed; regenerate notes.' WHERE session_id=?", (session_id,))
        return {'version_id': version}
    finally:
        store.close()


@app.post('/api/sessions/{session_id}/notes')
async def start_notes(session_id: str, request: Request):
    require_admin(request)
    store = FrameStore(DATA / 'receipts.db')
    try:
        row = store.db.execute('SELECT state FROM sessions WHERE id=?', (session_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        if row[0] != 'stopped' or recording_active or notes_lock.locked() or scheduled_sessions or (active_worker and active_worker.thread.is_alive()):
            raise HTTPException(409, 'Stop recording and wait for other processing before generating notes')
        scheduled_sessions.add(session_id)
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?, 'queued', NULL, NULL)", (session_id,))
    finally:
        store.close()
    async def run_notes():
        try:
            await process_notes(session_id)
        finally:
            scheduled_sessions.discard(session_id)
    asyncio.create_task(run_notes())
    return {'state': 'queued'}


@app.get('/api/sessions/{session_id}/audio/{channel}')
async def session_audio(session_id: str, channel: int, request: Request):
    cookie_ok = (request.headers.get('sec-fetch-site') == 'same-origin' and
                 secrets.compare_digest(request.cookies.get('verdict_audio', ''), TOKEN))
    if not cookie_ok:
        require_admin(request)
    if channel not in (0, 1):
        raise HTTPException(404)
    store = FrameStore(DATA / 'receipts.db')
    try:
        row = store.db.execute('SELECT state FROM sessions WHERE id=?', (session_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        if session_state(session_id, row[0]) == 'recording':
            raise HTTPException(409, 'Audio becomes available after recording stops')
        total = audio_length(store.db, session_id, channel)
        if total is None:
            raise HTTPException(404)
    finally:
        store.close()
    start, end, status = 0, total - 1, 200
    requested = request.headers.get('range')
    if requested:
        try:
            unit, spec = requested.split('=', 1)
            first, last = spec.split('-', 1)
            if unit != 'bytes' or ',' in spec or (first and not first.isascii()) or (last and not last.isascii()):
                raise ValueError()
            if first:
                if not first.isdecimal() or (last and not last.isdecimal()):
                    raise ValueError()
                start = int(first)
                end = min(int(last), total - 1) if last else total - 1
            else:
                if not last.isdecimal() or int(last) == 0:
                    raise ValueError()
                start = max(0, total - int(last))
                end = total - 1
            if start < 0 or start > end or start >= total:
                raise ValueError()
            status = 206
        except ValueError:
            return JSONResponse({'error': 'unsupported range'}, status_code=416, headers={'Content-Range': f'bytes */{total}'})
    headers = {'Accept-Ranges': 'bytes', 'Content-Length': str(end - start + 1)}
    if status == 206:
        headers['Content-Range'] = f'bytes {start}-{end}/{total}'
    return StreamingResponse(slice_chunks(wav_chunks(DATA / 'receipts.db', session_id, channel, total), start, end),
                             status_code=status, media_type='audio/wav', headers=headers)


@app.websocket('/ws/record')
async def record(ws: WebSocket):
    global recording_active, active_session, active_worker
    protocols = ws.headers.get('sec-websocket-protocol', '').split(',')
    expected = 'verdict.' + TOKEN
    if (ws.headers.get('host') not in HOSTS or ws.headers.get('origin') not in ORIGINS
            or not any(secrets.compare_digest(p.strip(), expected) for p in protocols)):
        await ws.close(code=1008)
        return
    await ws.accept(subprotocol=expected)
    store = FrameStore(DATA / 'receipts.db')
    session = None
    worker = None
    pump = None
    heartbeat_task = None
    actual_engine = None
    send_lock = asyncio.Lock()
    coverage_incomplete = False
    completed = False
    stopping = False
    def save_metric(metric,value):
        try:
            with store.db: telemetry.record(store.db,session,metric,value)
        except (ValueError,sqlite3.Error):
            pass  # Diagnostics must not interrupt audio capture.
    def save_recognition_failure(reason):
        try:
            row=store.db.execute('SELECT failures_json,actual_engine FROM speech_selection WHERE session_id=?',(session,)).fetchone()
            if row:
                failures=json.loads(row[0]);failures.append({'engine':row[1],'stage':'runtime','reason':str(reason)[:300]})
                with store.db: store.db.execute('UPDATE speech_selection SET failures_json=? WHERE session_id=?',(json.dumps(failures[-10:]),session))
        except (ValueError,sqlite3.Error):
            pass
    async def send(payload):
        async with send_lock:
            await ws.send_json(payload)

    async def companion_heartbeat():
        while True:
            await asyncio.sleep(5)
            with store.db:
                store.db.execute('UPDATE meeting_participation SET last_heartbeat=? WHERE session_id=? AND companion_enabled=1',(time.time(),session))

    async def pump_events():
        nonlocal coverage_incomplete
        dead_polls=0
        while True:
            try:
                event = worker.outbox.get_nowait()
            except queue.Empty:
                dead_polls=dead_polls+1 if not worker.thread.is_alive() else 0
                if dead_polls>=10:
                    coverage_incomplete=True
                    save_recognition_failure('Speech worker exited unexpectedly.')
                    await send({'type':'asr.status','state':'degraded','reason':'Speech worker exited unexpectedly. Audio remains saved; transcript coverage is incomplete.'})
                    return
                await asyncio.sleep(.05)
                continue
            dead_polls=0
            if event['type'] == 'asr.done':
                if not stopping:
                    coverage_incomplete=True
                    save_recognition_failure('Speech worker stopped while recording.')
                    await send({'type':'asr.status','state':'unavailable','reason':'Speech worker stopped. Audio remains saved; live transcript coverage is incomplete.'})
                return
            if event['type'] == 'asr.status' and event['state'] in ('unavailable','degraded'):
                coverage_incomplete = True
                save_recognition_failure(event.get('reason') or 'Speech recognition became unavailable.')
            if event['type']=='asr.language':
                channel=event.get('channel'); lang=event.get('language'); probability=event.get('probability')
                if channel in (0,1) and isinstance(lang,str) and len(lang)<=8 and (probability is None or (isinstance(probability,(int,float)) and not isinstance(probability,bool) and 0<=probability<=1)):
                    row=store.db.execute('SELECT detected_json FROM speech_languages WHERE session_id=?',(session,)).fetchone()
                    detected=json.loads(row[0]);detected[str(channel)]={'language':lang,'probability':probability,'source':'live'}
                    with store.db: store.db.execute('UPDATE speech_languages SET detected_json=? WHERE session_id=?',(json.dumps(detected),session))
            measurements=event.pop('_telemetry',{})
            if isinstance(measurements,dict):
                for metric,value in measurements.items(): save_metric(metric,value)
            if event['type'] == 'transcript.final':
                event['line_id'] = f"L{store.add_line(session, event)}"
                event['coverage_incomplete'] = coverage_incomplete
            await send(event)
    try:
        start = await ws.receive_json()
        if (start.get('type') != 'start' or start.get('proto') != 1
                or start.get('consent') is not True or start.get('sample_rate') != 16000
                or start.get('channels') not in (['mic'], ['tab'], ['mic', 'tab'])):
            raise ValueError('invalid start request')
        title = start.get('title', 'Untitled meeting')
        if not isinstance(title, str) or len(title) > 200:
            raise ValueError('invalid title')
        if recording_active or notes_lock.locked() or scheduled_sessions or (active_worker and active_worker.thread.is_alive()):
            raise ValueError('Another recording or notes job is active')
        allowed = {0 if ch == 'mic' else 1 for ch in start['channels']}
        engine_choice = start.get('speech_engine') or os.environ.get('VERDICT_LIVE_ASR', 'zipformer').lower()
        vocabulary = start.get('vocabulary')
        interval = start.get('update_seconds', 2)
        auto_diarize=start.get('auto_diarize',os.environ.get('VERDICT_AUTO_DIARIZE','').lower() in ('1','true','yes'))
        fallback=start.get('cpu_fallback',False)
        language=start.get('language','en')
        target=start.get('meeting_url')
        admitted=start.get('operator_admitted',False)
        notice=start.get('participant_notice',False)
        if not isinstance(admitted,bool) or not isinstance(notice,bool): raise ValueError('invalid participation settings')
        provider='Manual capture'
        external_ref=None
        if target:
            provider=validate_target(target)['provider']
            if not admitted or not notice or 'tab' not in start['channels']: raise ValueError('attended participation requires operator admission, notice and tab audio')
            parsed=urlsplit(target)
            external_ref=hmac.new(TOKEN.encode(),(parsed.hostname.lower()+parsed.path).encode(),hashlib.sha256).hexdigest()
        if not isinstance(auto_diarize,bool) or not isinstance(fallback,bool) or engine_choice not in ('whisper','zipformer','deepgram','audio-only') or language not in ('auto','en','en-IN','multi','hi','es','fr','de','pt','it','ja','ko','zh') or (engine_choice=='zipformer' and language!='en') or (engine_choice=='deepgram' and language not in ('en','en-IN','multi')) or (engine_choice=='whisper' and language in ('en-IN','multi')) or (vocabulary is not None and (not isinstance(vocabulary, str) or len(vocabulary) > 1000)) or isinstance(interval,bool) or not isinstance(interval, (int, float)) or not 0.5 <= interval <= 8:
            raise ValueError('invalid speech settings')
        if engine_choice=='deepgram':
            if start.get('cloud_consent') is not True: raise ValueError('cloud processing consent required')
            keyterms(vocabulary)
        recording_active = True
        session = store.start(title, True)
        active_session = session
        with store.db:
            store.db.execute('INSERT INTO speech_languages(session_id,selected) VALUES (?,?)',(session,'en-IN' if engine_choice=='deepgram' and language=='en' else language))
            store.db.execute('INSERT INTO speech_vocabulary(session_id,vocabulary) VALUES (?,?)',(session,vocabulary or ''))
            store.db.execute('INSERT INTO meeting_participation(session_id,provider,mode,admission_confirmed,notice_confirmed,external_ref) VALUES (?,?,?,?,?,?)',(session,provider,'attended' if target else 'manual',int(admitted),int(notice),external_ref))
        if engine_choice == 'audio-only':
            worker,actual_engine,failures=None,None,[]
        else:
            worker,actual_engine,failures=await speech_selection.choose(
            engine_choice,fallback and language=='en',
            lambda: WhisperProcessWorker(ROOT / 'models' / 'faster-whisper-small', vocabulary, interval, language),
            lambda: ASRWorker(ROOT / 'models' / 'sherpa-onnx-streaming-zipformer-en-2023-06-26'),
            deepgram=lambda: DeepgramWorker(sorted(allowed),vocabulary,'en-IN' if language=='en' else language))
        if not actual_engine and engine_choice=='whisper' and fallback and language!='en':
            failures.append({'engine':'zipformer','reason':'English-only fallback was not used for this language selection.'})
        active_worker = worker
        with store.db:
            store.db.execute('INSERT INTO speech_selection VALUES (?,?,?,?,?)',(session,engine_choice,actual_engine,int(fallback),json.dumps(failures)))
        heartbeat_task=asyncio.create_task(companion_heartbeat())
        await send({'type': 'ready', 'session_id': session, 'transcription': 'starting' if actual_engine else 'unavailable', 'engine': engine_choice})
        reason='; '.join(f"{x['engine']}: {x['reason']}" for x in failures)
        if actual_engine:
            await send({'type':'asr.status','state':'ready','engine':actual_engine,'reason':reason})
            pump = asyncio.create_task(pump_events())
        else:
            coverage_incomplete=True
            await send({'type':'asr.status','state':'unavailable','reason':(reason or 'No recognition engine was initialized.')+' Audio-only recording; full-recording refinement can be attempted after saving.'})
        started = time.monotonic()
        while True:
            message = await ws.receive()
            if message['type'] == 'websocket.disconnect':
                break
            if message.get('bytes') is not None:
                frame = Frame.parse(message['bytes'])
                if frame.channel not in allowed or frame.capture_ms > 8 * 3600 * 1000 or time.monotonic() - started > 8 * 3600:
                    raise ValueError('channel or session limit')
                replayed = store.contains(session, frame)
                journal_start=time.monotonic()
                ack = store.append(session, frame)
                journal_ms=(time.monotonic()-journal_start)*1000
                await send({'type': 'ack', 'channel': frame.channel, 'sequence': ack, 'durable': True})
                if frame.sequence % 20 == 0:
                    save_metric('journal_ms',journal_ms)
                if not replayed and not coverage_incomplete and worker is not None and not worker.push(frame):
                    coverage_incomplete = True
                    save_recognition_failure('Inference queue full; live transcript is incomplete.')
                    await send({'type': 'asr.status', 'state': 'degraded', 'reason': 'Inference queue full; audio remains saved, transcript is incomplete.'})
            elif message.get('text') is not None:
                control = json.loads(message['text'])
                if isinstance(control,dict) and control.get('type')=='highlight':
                    position=control.get('capture_ms')
                    if isinstance(position,bool) or not isinstance(position,int) or not 0<=position<=8*3600*1000:
                        raise ValueError('invalid highlight position')
                    end=store.db.execute('SELECT MAX(capture_ms + length(pcm)/32) FROM frames WHERE session_id=?',(session,)).fetchone()[0]
                    if end is None:
                        await send({'type':'highlight.status','state':'unavailable','reason':'No audio has been saved yet.'})
                    else:
                        with store.db:
                            cursor=store.db.execute('INSERT INTO meeting_highlights(session_id,capture_ms) VALUES (?,?)',(session,min(position,int(end))))
                        await send({'type':'highlight.status','state':'saved','capture_ms':min(position,int(end)),'id':cursor.lastrowid})
                    continue
                if isinstance(control,dict) and control.get('type')=='telemetry':
                    if control.get('metric') not in ('ack_round_trip_ms','audio_position_to_paint_opportunity_ms','partial_audio_position_to_paint_ms','final_audio_position_to_paint_ms','browser_receive_to_paint_opportunity_ms'):
                        raise ValueError('invalid telemetry metric')
                    value=control.get('value')
                    if isinstance(value,bool) or not isinstance(value,(int,float)) or not 0<=value<=600000: raise ValueError('invalid telemetry value')
                    save_metric(control['metric'],value)
                    continue
                if not isinstance(control, dict) or control.get('type') != 'stop':
                    raise ValueError('invalid control')
                stopping=True
                if actual_engine and worker and not worker.finish():
                    coverage_incomplete = True
                if pump:
                    try:
                        await asyncio.wait_for(asyncio.shield(pump), timeout=15)
                    except asyncio.TimeoutError:
                        coverage_incomplete = True
                        if worker and callable(getattr(worker.thread,'terminate',None)) and worker.thread.is_alive():
                            worker.thread.terminate()
                            await asyncio.to_thread(worker.thread.join, 5)
                with store.db:
                    changed=store.db.execute("UPDATE sessions SET state='stopped' WHERE id=? AND state='recording'",(session,))
                    if changed.rowcount!=1: raise ValueError('session is not recording')
                    store.db.execute('INSERT OR REPLACE INTO transcript_coverage VALUES (?, ?)', (session, 'incomplete' if coverage_incomplete else 'finished'))
                    store.db.execute("INSERT OR REPLACE INTO refinement_jobs VALUES (?, 'queued', NULL)", (session,))
                    jobs.queue_pipeline(store.db,session,auto_diarize)
                completed = True
                await send({'type': 'stopped', 'session_id': session, 'transcription': 'incomplete' if coverage_incomplete else 'finished'})
                break
    except (ValueError, TypeError, json.JSONDecodeError):
        if ws.application_state == WebSocketState.CONNECTED:
            await ws.send_json({'type': 'error', 'message': 'Invalid recording data; recording interrupted.'})
            await ws.close(code=1008)
    except WebSocketDisconnect:
        pass
    finally:
        if heartbeat_task:
            heartbeat_task.cancel()
            try: await heartbeat_task
            except asyncio.CancelledError: pass
        if worker and worker.thread.is_alive():
            worker.finish()
            if not completed and callable(getattr(worker.thread,'terminate',None)):
                worker.thread.terminate()
                await asyncio.to_thread(worker.thread.join, 5)
        if session:
            with store.db:
                store.db.execute('UPDATE meeting_participation SET companion_enabled=0 WHERE session_id=?',(session,))
                store.db.execute('UPDATE companion_participants SET revoked=1 WHERE session_id=?',(session,))
                store.db.execute('UPDATE companion_invitations SET revoked=1 WHERE session_id=?',(session,))
            if not completed:
                with store.db:
                    store.db.execute("INSERT OR REPLACE INTO transcript_coverage VALUES (?, 'incomplete')", (session,))
            active_session = None
            recording_active = False
        if pump and not pump.done():
            pump.cancel()
        store.close()
        if completed and session not in scheduled_sessions:
            scheduled_sessions.add(session)
            asyncio.create_task(process_after_stop(session, worker))
