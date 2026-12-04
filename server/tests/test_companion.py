import json
import sqlite3
import sys
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts.audio import Frame
from receipts import companion_core as core
from receipts.meeting_bot.providers import validate_target

@pytest.mark.parametrize('url,provider',[
 ('https://meet.google.com/abc-defg-hij','Google Meet'),
 ('https://teams.microsoft.com/l/meetup-join/abc/123?context=abc','Microsoft Teams'),
 ('https://zoom.us/j/123456789?pwd=secret','Zoom')])
def test_supported_meeting_targets(url,provider): assert validate_target(url)['provider']==provider

@pytest.mark.parametrize('url',['http://meet.google.com/abc-defg-hij','https://meet.google.com.evil.test/abc-defg-hij','https://meet.google.com@evil.test/abc-defg-hij','https://127.0.0.1/j/123456789','https://zoom.us/j/123456789/../../x','https://zoom.us:99999/j/123456789','https://teams.microsoft.com/redirect?url=http://localhost','https://zoom.us/j/123456789#fragment'])
def test_malicious_meeting_targets_rejected(url):
    with pytest.raises(ValueError): validate_target(url)

@pytest.fixture
def scenario(tmp_path,monkeypatch):
    from receipts import companion
    monkeypatch.setattr(companion,'DATA',tmp_path)
    store=FrameStore(tmp_path/'receipts.db');sid=store.start('Private fixture',True)
    with store.db: store.db.execute("INSERT INTO meeting_participation(session_id,provider,mode,admission_confirmed,notice_confirmed,companion_enabled,last_heartbeat) VALUES (?, 'Manual capture','manual',0,1,1,?)",(sid,time.time()))
    store.append(sid,Frame(0,0,0,b'\0\0'*16000))
    store.add_line(sid,{'channel':0,'t_start_ms':0,'t_end_ms':500,'text':'The team chose a local venue.'})
    store.close()
    with TestClient(companion.app) as client:
        yield client,tmp_path,sid

def invite(path,sid,name,scope='full'):
    db=core.connect(path/'receipts.db')
    try: return core.issue(db,sid,name,scope,30)
    finally: db.close()

def redeem(client,token,name):
    response=client.post('/companion/redeem',json={'token':token,'name':name})
    assert response.status_code==200
    return {'Authorization':'Bearer '+response.json()['session_token']}

def test_three_participants_private_history_late_catchup_and_access_policy(scenario):
    client,path,sid=scenario
    a=redeem(client,invite(path,sid,'A'),'A');b=redeem(client,invite(path,sid,'B'),'B')
    late=redeem(client,invite(path,sid,'Late','full'),'Late')
    restricted=redeem(client,invite(path,sid,'Restricted','from_entry'),'Restricted')
    r=client.post('/companion/questions',headers=late,json={'question':'Catch me up','period':'before_entry'})
    assert r.status_code==200 and r.json()['sources'][0]['quote']=='The team chose a local venue.'
    assert client.post('/companion/questions',headers=restricted,json={'question':'Catch me up','period':'before_entry'}).status_code==403
    assert client.get('/companion/state',headers=restricted).json()['lines']==[]
    assert client.post('/companion/questions',headers=a,json={'question':'venue'}).status_code==200
    assert len(client.get('/companion/questions',headers=a).json()['questions'])==1
    assert client.get('/companion/questions',headers=b).json()['questions']==[]
    assert client.get('/api/bootstrap',headers=a).status_code==404
    assert client.get('/api/sessions',headers=a).status_code==404
    assert client.get('/companion/questions/other-person',headers=a).status_code==404
    state=client.get('/companion/state',headers=b).json()
    assert 'question' not in json.dumps(state) and state['audio_received'] is True
    assert 'not the external meeting join time' in r.json()['coverage']

def test_one_use_expiration_revocation_and_end(scenario):
    client,path,sid=scenario;token=invite(path,sid,'A');a=redeem(client,token,'A')
    assert client.post('/companion/redeem',json={'token':token,'name':'Second'}).status_code==403
    expired=invite(path,sid,'B');db=core.connect(path/'receipts.db')
    with db: db.execute('UPDATE companion_invitations SET expires=? WHERE token_hash=?',(time.time()-1,core.digest(expired)))
    db.close();assert client.post('/companion/redeem',json={'token':expired,'name':'B'}).status_code==403
    assert client.post('/companion/leave',headers=a).status_code==200
    assert client.get('/companion/state',headers=a).status_code==403
    c=redeem(client,invite(path,sid,'C'),'C');db=core.connect(path/'receipts.db')
    with db: db.execute('UPDATE meeting_participation SET companion_enabled=0 WHERE session_id=?',(sid,))
    db.close();assert client.get('/companion/state',headers=c).status_code==403

def test_no_transcript_no_invented_answer_and_rate_limit(scenario):
    client,path,sid=scenario
    db=core.connect(path/'receipts.db')
    with db: db.execute('DELETE FROM lines WHERE session_id=?',(sid,))
    db.close();a=redeem(client,invite(path,sid,'A'),'A')
    r=client.post('/companion/questions',headers=a,json={'question':'Catch me up'})
    assert r.status_code==200 and r.json()['mode']=='extractive' and r.json()['sources']==[]
    assert 'No matching finalized' in r.json()['text']
    for _ in range(9): assert client.post('/companion/questions',headers=a,json={'question':'Catch me up'}).status_code==200
    assert client.post('/companion/questions',headers=a,json={'question':'Catch me up'}).status_code==429


def test_heartbeat_expiry_revokes_access_and_cross_meeting_isolation(scenario):
    client,path,sid=scenario
    a=redeem(client,invite(path,sid,'A'),'A')
    other=FrameStore(path/'receipts.db');other_id=other.start('Other meeting',True)
    with other.db: other.db.execute("INSERT INTO meeting_participation(session_id,provider,mode,admission_confirmed,notice_confirmed,companion_enabled,last_heartbeat) VALUES (?, 'Manual capture','manual',0,1,1,?)",(other_id,time.time()))
    other.add_line(other_id,{'channel':0,'t_start_ms':0,'t_end_ms':100,'text':'SECRET OTHER MEETING'})
    other.close();answer=client.post('/companion/questions',headers=a,json={'question':'Catch me up'}).json()
    assert 'SECRET OTHER MEETING' not in json.dumps(answer)
    db=core.connect(path/'receipts.db')
    with db:db.execute('UPDATE meeting_participation SET last_heartbeat=? WHERE session_id=?',(time.time()-21,sid))
    db.close();assert client.get('/companion/state',headers=a).status_code==403


def test_invitation_revocation_and_personal_identity_uncertainty(scenario):
    client,path,sid=scenario;token=invite(path,sid,'Person');db=core.connect(path/'receipts.db')
    with db:db.execute('UPDATE companion_invitations SET revoked=1 WHERE token_hash=?',(core.digest(token),))
    db.close();assert client.post('/companion/redeem',json={'token':token,'name':'Person'}).status_code==403
    a=redeem(client,invite(path,sid,'Person'),'Person')
    answer=client.post('/companion/questions',headers=a,json={'question':'What are my responsibilities?'}).json()
    assert 'does not establish' in answer['text'] and not answer['sources']


def test_provider_redirect_parameters_rejected():
    with pytest.raises(ValueError):validate_target('https://meet.google.com/abc-defg-hij?next=https%3A%2F%2Fevil.example')


def test_gap_disclosure_and_snapshot_excludes_private_questions(scenario):
    from receipts import sharing
    client,path,sid=scenario
    store=FrameStore(path/'receipts.db')
    store.append(sid,Frame(0,1,1500,b'\0\0'*1600));store.close()
    participant=redeem(client,invite(path,sid,'A'),'A')
    result=client.post('/companion/questions',headers=participant,json={'question':'Catch me up'}).json()
    assert result['journal_coverage']['known_gaps']==[{'channel':0,'start_ms':1000,'end_ms':1500}]
    assert 'unsent' in result['journal_coverage']['note']
    store=FrameStore(path/'receipts.db');store.stop(sid)
    version=store.create_version(sid,'manual',[{'channel':0,'start_ms':0,'end_ms':500,'text':'The team chose a local venue.'}])
    snapshot=sharing.make_snapshot(store,sid,version,include_evidence=True)
    assert 'Catch me up' not in json.dumps(snapshot)
    store.close()


def test_request_cannot_select_another_identity_or_meeting(scenario):
    client,path,sid=scenario;a=redeem(client,invite(path,sid,'A'),'A');b=redeem(client,invite(path,sid,'B'),'B')
    assert client.post('/companion/questions',headers=a,json={'question':'hello','participant_id':'B'}).status_code==422
    assert client.post('/companion/questions',headers=a,json={'question':'hello','session_id':'other'}).status_code==422
    assert client.get('/companion/questions?participant_id=anything',headers=a).json()['questions']==[]
    assert client.get('/companion/questions',headers=b).json()['questions']==[]
    assert client.get('/api/sessions/'+sid+'/audio/0',headers=a).status_code==404


def test_decision_intent_returns_only_actual_excerpt(scenario):
    client,path,sid=scenario;a=redeem(client,invite(path,sid,'A'),'A')
    result=client.post('/companion/questions',headers=a,json={'question':'What decisions were discussed?'}).json()
    assert result['mode']=='extractive' and result['sources'][0]['quote']=='The team chose a local venue.'
    assert result['sources'][0]['start_char']==0 and result['sources'][0]['end_char']==len(result['sources'][0]['quote'])
    assert 'not verified decisions' in result['text']


def test_catchup_orders_cross_channel_events_by_capture_timeline(scenario):
    client,path,sid=scenario
    store=FrameStore(path/'receipts.db')
    store.add_line(sid,{'channel':1,'t_start_ms':900,'t_end_ms':950,'text':'Later tab speech.'})
    store.add_line(sid,{'channel':0,'t_start_ms':600,'t_end_ms':700,'text':'Earlier microphone speech.'})
    store.close()
    participant=redeem(client,invite(path,sid,'Late'),'Late')
    result=client.post('/companion/questions',headers=participant,json={'question':'Catch me up','period':'before_entry'})
    assert result.status_code==200
    assert [s['quote'] for s in result.json()['sources']]==['The team chose a local venue.','Earlier microphone speech.','Later tab speech.']


def test_context_stitching_respects_channel_scope_and_relevance(scenario):
    client,path,sid=scenario
    store=FrameStore(path/'receipts.db')
    store.add_line(sid,{'channel':0,'t_start_ms':1100,'t_end_ms':1300,'text':'We chose PostgreSQL as'})
    store.add_line(sid,{'channel':0,'t_start_ms':1300,'t_end_ms':1500,'text':'the primary database instead of MongoDB.'})
    store.add_line(sid,{'channel':1,'t_start_ms':1300,'t_end_ms':1500,'text':'Unrelated deadline discussion.'})
    store.close()
    a=redeem(client,invite(path,sid,'A'),'A')
    answer=client.post('/companion/questions',headers=a,json={'question':'Which database did we choose?'}).json()
    assert [s['quote'] for s in answer['sources']]==['We chose PostgreSQL as','the primary database instead of MongoDB.']


def test_followup_retrieves_only_own_prior_question(scenario):
    client,path,sid=scenario
    store=FrameStore(path/'receipts.db')
    store.add_line(sid,{'channel':0,'t_start_ms':100,'t_end_ms':200,'text':'The authentication API is due Monday.'})
    store.close()
    a=redeem(client,invite(path,sid,'A'),'A'); b=redeem(client,invite(path,sid,'B'),'B')
    client.post('/companion/questions',headers=a,json={'question':'Who owns authentication API?'})
    own=client.post('/companion/questions',headers=a,json={'question':'And what about that?'}).json()
    other=client.post('/companion/questions',headers=b,json={'question':'And what about that?'}).json()
    assert any('authentication API' in source['quote'] for source in own['sources'])
    assert all('authentication API' not in source['quote'] for source in other['sources'])


def test_stitching_does_not_cross_entry_boundary(scenario):
    client,path,sid=scenario
    store=FrameStore(path/'receipts.db')
    store.add_line(sid,{'channel':0,'t_start_ms':800,'t_end_ms':950,'text':'A confidential earlier fragment'})
    store.add_line(sid,{'channel':0,'t_start_ms':1050,'t_end_ms':1200,'text':'database decision is pending.'})
    store.close()
    participant=redeem(client,invite(path,sid,'Restricted','from_entry'),'Restricted')
    result=client.post('/companion/questions',headers=participant,json={'question':'database decision'}).json()
    assert [s['quote'] for s in result['sources']]==['database decision is pending.']
