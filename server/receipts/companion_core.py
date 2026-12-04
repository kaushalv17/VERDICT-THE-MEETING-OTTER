"""Meeting-scoped companion storage, with separately authenticated bearer sessions."""
import hashlib
import json
import re
import secrets
import sqlite3
import time
from pathlib import Path

SCHEMA='''
CREATE TABLE IF NOT EXISTS meeting_participation (
 session_id TEXT PRIMARY KEY REFERENCES sessions(id), provider TEXT NOT NULL, mode TEXT NOT NULL,
 admission_confirmed INTEGER NOT NULL, notice_confirmed INTEGER NOT NULL, companion_enabled INTEGER NOT NULL DEFAULT 0, last_heartbeat REAL, external_ref TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS companion_invitations (
 token_hash TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id), intended_name TEXT NOT NULL,
 scope TEXT NOT NULL CHECK(scope IN ('from_entry','full')), expires REAL NOT NULL,
 redeemed INTEGER NOT NULL DEFAULT 0, revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS companion_participants (
 id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, invitation_hash TEXT NOT NULL REFERENCES companion_invitations(token_hash),
 session_id TEXT NOT NULL REFERENCES sessions(id), display_name TEXT NOT NULL, scope TEXT NOT NULL,
 entry_ms INTEGER NOT NULL, expires REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, entered_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS companion_questions (
 id TEXT PRIMARY KEY, participant_id TEXT NOT NULL REFERENCES companion_participants(id), session_id TEXT NOT NULL REFERENCES sessions(id),
 question TEXT NOT NULL, answer_json TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS companion_question_owner ON companion_questions(participant_id,created);
CREATE INDEX IF NOT EXISTS companion_question_meeting ON companion_questions(session_id,created);
'''

def digest(value): return hashlib.sha256(value.encode('ascii')).hexdigest()

def connect(path):
    if not Path(path).is_file(): raise FileNotFoundError('Meeting database is not available')
    db=sqlite3.connect(path,timeout=5);db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON');return db

def issue(db,session,name,scope,minutes):
    if scope not in ('from_entry','full') or not isinstance(name,str) or not name.strip() or len(name)>80 or not 1<=minutes<=240: raise ValueError('Invalid invitation settings')
    token=secrets.token_urlsafe(32)
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute("SELECT s.state,p.companion_enabled,p.last_heartbeat FROM sessions s JOIN meeting_participation p ON p.session_id=s.id WHERE s.id=?",(session,)).fetchone()
        if not row or row['state']!='recording' or not row['companion_enabled'] or not row['last_heartbeat'] or row['last_heartbeat']<time.time()-20: raise ValueError('Companion access is not enabled for an active meeting')
        if db.execute('SELECT COUNT(*) FROM companion_invitations WHERE session_id=? AND revoked=0 AND expires>?',(session,time.time())).fetchone()[0]>=32: raise ValueError('Invitation limit reached')
        db.execute('INSERT INTO companion_invitations(token_hash,session_id,intended_name,scope,expires) VALUES (?,?,?,?,?)',(digest(token),session,name.strip(),scope,time.time()+minutes*60))
    return token

def redeem(db,token,name):
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,64}',token) or not isinstance(name,str) or not name.strip() or len(name)>80: raise ValueError('Invalid invitation')
    token_hash=digest(token);now=time.time();secret=secrets.token_urlsafe(32);pid=secrets.token_hex(16)
    with db:
        db.execute('BEGIN IMMEDIATE')
        invite=db.execute('''SELECT i.* FROM companion_invitations i JOIN sessions s ON s.id=i.session_id
            JOIN meeting_participation m ON m.session_id=i.session_id WHERE i.token_hash=? AND i.redeemed=0 AND i.revoked=0 AND i.expires>? AND s.state='recording' AND m.companion_enabled=1 AND m.last_heartbeat>?''',(token_hash,now,now-20)).fetchone()
        if not invite: raise ValueError('Invitation unavailable')
        db.execute('UPDATE companion_invitations SET redeemed=1 WHERE token_hash=?',(token_hash,))
        entry=db.execute('SELECT COALESCE(MAX(capture_ms+length(pcm)/32),0) FROM frames WHERE session_id=?',(invite['session_id'],)).fetchone()[0]
        db.execute('INSERT INTO companion_participants VALUES (?,?,?,?,?,?,?,?,?,?)',(pid,digest(secret),token_hash,invite['session_id'],name.strip(),invite['scope'],entry,invite['expires'],0,now))
    return secret

def participant(db,token):
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,64}',token): return None
    return db.execute('''SELECT p.*,s.title,s.state,m.companion_enabled FROM companion_participants p JOIN sessions s ON s.id=p.session_id
      JOIN meeting_participation m ON m.session_id=p.session_id JOIN companion_invitations i ON i.token_hash=p.invitation_hash
      WHERE p.token_hash=? AND p.revoked=0 AND i.revoked=0 AND p.expires>? AND m.companion_enabled=1 AND m.last_heartbeat>? AND s.state='recording' ''',(digest(token),time.time(),time.time()-20)).fetchone()

def lines(db,p,after=0,limit=100,end_ms=None):
    floor=p['entry_ms'] if p['scope']=='from_entry' else 0
    return db.execute('''SELECT id,channel,t_start_ms,t_end_ms,text FROM lines WHERE session_id=? AND id>? AND t_start_ms>=? AND (? IS NULL OR t_end_ms<=?) ORDER BY id LIMIT ?''',(p['session_id'],after,floor,end_ms,end_ms,limit)).fetchall()

def coverage(db,p,upper=None):
    floor=p['entry_ms'] if p['scope']=='from_entry' else 0
    rows=db.execute('''SELECT channel,sequence,capture_ms,size FROM
      (SELECT channel,sequence,capture_ms,length(pcm) AS size FROM frames WHERE session_id=? AND capture_ms>=? AND (? IS NULL OR capture_ms<?) ORDER BY rowid DESC LIMIT 1001)
      ORDER BY channel,sequence''',(p['session_id'],floor,upper,upper)).fetchall()
    truncated=len(rows)>1000
    ends={}; gaps=[]
    for row in rows:
        channel=row['channel'];start=row['capture_ms'];end=start+row['size']//32
        if channel in ends and start>ends[channel]+2 and len(gaps)<20: gaps.append({'channel':channel,'start_ms':ends[channel],'end_ms':start})
        ends[channel]=max(ends.get(channel,0),end)
    return {'known_gaps':gaps,'scan_limited':truncated,'note':'Checks only saved frame timestamps; missing unsent audio and incomplete recognition may not be detectable.'}

def answer(db,p,question,period='so_far'):
    if not isinstance(question,str) or not question.strip() or len(question)>500 or period not in ('so_far','before_entry','recent'): raise ValueError('Invalid question')
    # Reject an already exhausted quota before optional transcript retrieval.
    # The transaction below repeats these checks to handle concurrent requests.
    now=time.time()
    if db.execute('SELECT COUNT(*) FROM companion_questions WHERE participant_id=? AND created>?',(p['id'],now-60)).fetchone()[0]>=10: raise ValueError('Question limit reached; wait one minute')
    if db.execute('SELECT COUNT(*) FROM companion_questions WHERE session_id=? AND created>?',(p['session_id'],now-60)).fetchone()[0]>=60: raise ValueError('Meeting question limit reached; try again shortly')
    if re.search(r'\bbefore\s+i\s+(?:joined|opened|arrived)\b',question,re.I): period='before_entry'
    if period=='before_entry' and p['scope']!='full': raise PermissionError('Earlier discussion was not authorized')
    floor=p['entry_ms'] if p['scope']=='from_entry' else 0
    if period=='recent':
        latest=db.execute('SELECT COALESCE(MAX(capture_ms+length(pcm)/32),0) FROM frames WHERE session_id=?',(p['session_id'],)).fetchone()[0]
        floor=max(floor,latest-300000)
    upper=p['entry_ms'] if period=='before_entry' else 8*3600*1000
    rows=db.execute('SELECT id,channel,t_start_ms,t_end_ms,text FROM lines WHERE session_id=? AND t_start_ms>=? AND t_end_ms<=? ORDER BY t_start_ms DESC,id DESC LIMIT 500',(p['session_id'],floor,upper)).fetchall()
    # A short follow-up can use only this participant's previous question as a
    # retrieval hint. The current request still controls the authorized range.
    retrieval_question=question
    if re.match(r'^\s*(?:and|what about|when is it|who is it|why|when)\b', question, re.I):
        previous=db.execute('SELECT question FROM companion_questions WHERE participant_id=? AND session_id=? ORDER BY created DESC LIMIT 1',(p['id'],p['session_id'])).fetchone()
        if previous: retrieval_question+=' '+previous['question']
    stop={'what','when','where','which','have','happened','meeting','catch','before','after','about','decisions','responsibilities','please','sofar','that','does','did','were','will','latest','handle','decide','decided'}
    words=set(x for x in re.findall(r'\w+',retrieval_question.casefold()) if len(x)>2 and x not in stop)
    catch=bool(re.search(r'catch|happened|before i',question,re.I))
    intent=None
    if re.search(r'\b(?:decision|decide|chosen|chose)',question,re.I): intent=r'\b(?:decid\w*|agree\w*|cho(?:se|sen)|select\w*)\b'
    elif re.search(r'\b(?:responsibilit|commitment|assignment|task)',question,re.I): intent=r'\b(?:will|shall|assign\w*|responsib\w*|deliver\w*)\b'
    elif re.search(r'\b(?:deadline|due date)',question,re.I): intent=r'\b(?:deadline|due|before|by)\b'
    elif re.search(r'\b(?:unresolved|open questions|clarif)',question,re.I): intent=r'\b(?:unresolved|pending|unclear|question|clarif\w*)\b'
    if catch:
        picked=list(rows[:8])
    else:
        def relevance(row):
            text=row['text'].casefold()
            matches=sum(1 for word in words if re.search(r'\b'+re.escape(word)+r'\b',text))
            return matches*4+(1 if intent and re.search(intent,text,re.I) else 0)
        ranked=sorted(rows,key=lambda row:(relevance(row),row['t_start_ms']),reverse=True)
        best=relevance(ranked[0]) if ranked else 0
        picked=[r for r in ranked if relevance(r)>0 and (best<4 or relevance(r)>=4)][:5]
        # Only stitch immediately adjacent same-channel fragments, within the
        # already authorized query result and a bounded time gap.
        chronological=sorted(rows,key=lambda row:(row['t_start_ms'],row['id']))
        by_channel={}
        for row in chronological: by_channel.setdefault(row['channel'],[]).append(row)
        selected={r['id']:r for r in picked}
        for row in list(picked):
            channel=by_channel[row['channel']]; index=next(i for i,r in enumerate(channel) if r['id']==row['id'])
            if index and not re.search(r'[.!?][\"\']?\s*$',channel[index-1]['text']) and row['t_start_ms']-channel[index-1]['t_end_ms']<=3000:
                selected[channel[index-1]['id']]=channel[index-1]
            if index+1<len(channel) and not re.search(r'[.!?][\"\']?\s*$',row['text']) and channel[index+1]['t_start_ms']-row['t_end_ms']<=3000:
                selected[channel[index+1]['id']]=channel[index+1]
        picked=list(selected.values())[:10]
    personal=bool(re.search(r'\bmy\s+(?:responsibilities|tasks|commitments|assignments)\b',question,re.I))
    if personal: picked=[]
    picked.sort(key=lambda r:(r['t_start_ms'],r['id']))
    sources=[{'id':'L'+str(r['id']),'source':'live_final','channel':r['channel'],'start_ms':r['t_start_ms'],'end_ms':r['t_end_ms'],'start_char':0,'end_char':len(r['text'][:2000]),'quote':r['text'][:2000]} for r in picked]
    reason_question=bool(re.match(r'^\s*why\b',question,re.I))
    response={'mode':'extractive','text':('A companion display name does not establish your meeting identity, so personal responsibilities cannot be determined.' if personal else 'The reason is unavailable from extractive retrieval alone. Review the source excerpts; no explanation is inferred.' if reason_question else 'Relevant finalized transcript excerpts follow. They are not verified decisions or assignments.' if sources else 'No matching finalized transcript is available in your authorized range. Audio may still be recording or recognition may be unavailable.'),
              'sources':sources,'watermark':max((r['id'] for r in rows),default=0),'journal_coverage':coverage(db,p,upper if period=='before_entry' else None),'coverage':'Live transcript may be incomplete. The assistant entry time is based on the last journaled audio position, not the external meeting join time. Speaker identity is unverified.'}
    # Keep the write lock short so optional questions do not hold it during retrieval.
    now=time.time()
    with db:
        db.execute('BEGIN IMMEDIATE')
        active=db.execute("SELECT 1 FROM companion_participants p JOIN meeting_participation m ON m.session_id=p.session_id JOIN sessions s ON s.id=p.session_id JOIN companion_invitations i ON i.token_hash=p.invitation_hash WHERE p.id=? AND p.session_id=? AND p.revoked=0 AND i.revoked=0 AND p.expires>? AND m.companion_enabled=1 AND m.last_heartbeat>? AND s.state='recording'",(p['id'],p['session_id'],now,now-20)).fetchone()
        if not active: raise PermissionError('Session unavailable')
        if db.execute('SELECT COUNT(*) FROM companion_questions WHERE participant_id=? AND created>?',(p['id'],now-60)).fetchone()[0]>=10: raise ValueError('Question limit reached; wait one minute')
        if db.execute('SELECT COUNT(*) FROM companion_questions WHERE session_id=? AND created>?',(p['session_id'],now-60)).fetchone()[0]>=60: raise ValueError('Meeting question limit reached; try again shortly')
        db.execute('INSERT INTO companion_questions VALUES (?,?,?,?,?,?)',(secrets.token_hex(16),p['id'],p['session_id'],question.strip(),json.dumps(response,ensure_ascii=False),now))
    return response
