"""Restricted live companion. Does not import or mount the administrative app."""
import json
import os
import sqlite3
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from . import companion_core as core

ROOT=Path(__file__).resolve().parents[2]
DATA=Path(os.environ.get('VERDICT_DATA_DIR',ROOT/'data'))
WEB=ROOT/'apps'/'companion'
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

@app.middleware('http')
async def security(request,call_next):
    if request.method=='POST':
        length=request.headers.get('content-length','')
        if not length.isdecimal() or not 0<=int(length)<=4096:
            return JSONResponse({'detail':'Invalid request size'},status_code=413,headers={'Cache-Control':'no-store'})
    try: response=await call_next(request)
    except (sqlite3.Error,OSError): response=JSONResponse({'detail':'Meeting service is unavailable'},status_code=503)
    response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response

class Redeem(BaseModel):
    model_config=ConfigDict(extra='forbid')
    token:str=Field(min_length=40,max_length=64)
    name:str=Field(min_length=1,max_length=80)
class Question(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question:str=Field(min_length=1,max_length=500)
    period:str='so_far'

def auth(db,request):
    header=request.headers.get('authorization','')
    p=core.participant(db,header[7:] if header.startswith('Bearer ') else '')
    if not p: raise HTTPException(403,'Session unavailable or ended')
    return p

@app.get('/')
async def page(): return FileResponse(WEB/'index.html')
@app.get('/companion/health')
async def health(): return {'service':'verdict-companion'}
@app.get('/companion.js')
async def javascript(): return FileResponse(WEB/'companion.js',media_type='application/javascript')
@app.get('/companion.css')
async def css(): return FileResponse(WEB/'companion.css',media_type='text/css')

@app.post('/companion/redeem')
def redeem(body:Redeem):
    db=core.connect(DATA/'receipts.db')
    try:
        try: token=core.redeem(db,body.token,body.name)
        except ValueError: raise HTTPException(403,'Invitation unavailable')
        return {'session_token':token}
    finally: db.close()

@app.get('/companion/state')
def state(request:Request,after:int=0):
    if after<0: raise HTTPException(422,'Invalid cursor')
    db=core.connect(DATA/'receipts.db')
    try:
        p=auth(db,request);rows=core.lines(db,p,after=after,limit=100)
        audio=db.execute('SELECT capture_ms,length(pcm) FROM frames WHERE session_id=? ORDER BY capture_ms DESC LIMIT 1',(p['session_id'],)).fetchone()
        speech=db.execute('SELECT actual_engine,failures_json FROM speech_selection WHERE session_id=?',(p['session_id'],)).fetchone()
        failures=json.loads(speech['failures_json']) if speech else []
        recognition='unavailable' if not speech or not speech['actual_engine'] or any(x.get('stage')=='runtime' for x in failures) else 'active'
        return {'title':p['title'],'display_name':p['display_name'],'scope':p['scope'],'entry_ms':p['entry_ms'],
                'recording':'active','audio_received':audio is not None,'audio_position_ms':audio[0]+audio[1]//32 if audio else 0,'recognition':recognition,
                'coverage':'Live recognition may be incomplete; channels do not verify speaker identities.',
                'journal_coverage':core.coverage(db,p),
                'lines':[dict(row) for row in rows]}
    finally: db.close()

@app.post('/companion/questions')
def ask(body:Question,request:Request):
    db=core.connect(DATA/'receipts.db')
    try:
        p=auth(db,request)
        try: return core.answer(db,p,body.question,body.period)
        except PermissionError as exc: raise HTTPException(403,str(exc)) from exc
        except ValueError as exc: raise HTTPException(429,str(exc)) from exc
    finally: db.close()

@app.get('/companion/questions')
def own_questions(request:Request):
    db=core.connect(DATA/'receipts.db')
    try:
        p=auth(db,request)
        rows=db.execute('SELECT question,answer_json,created FROM companion_questions WHERE participant_id=? AND session_id=? ORDER BY created DESC LIMIT 25',(p['id'],p['session_id'])).fetchall()
        return {'questions':[{'question':r['question'],'answer':json.loads(r['answer_json']),'created':r['created']} for r in rows]}
    finally: db.close()

@app.post('/companion/leave')
def leave(request:Request):
    db=core.connect(DATA/'receipts.db')
    try:
        p=auth(db,request)
        with db: db.execute('UPDATE companion_participants SET revoked=1 WHERE id=?',(p['id'],))
        return {'left':True}
    finally: db.close()
