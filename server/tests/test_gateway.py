import importlib
import sqlite3
import struct
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    monkeypatch.setenv('VERDICT_DATA_DIR', str(tmp_path))
    import receipts.app
    module = importlib.reload(receipts.app)
    with TestClient(module.app, base_url='http://localhost:8000') as client:
        yield client, tmp_path


def test_host_origin_and_websocket_auth(gateway):
    client, _ = gateway
    assert client.get('/api/bootstrap', headers={'host': 'evil.example'}).status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin': 'http://evil.example'}, subprotocols=['verdict.bad']):
            pass
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin': 'http://localhost:8000'}, subprotocols=['verdict.bad']):
            pass


def test_frame_commit_ack_and_stop(gateway, monkeypatch):
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    class SilentEngine:
        def __init__(self, model_dir): pass
        def accept(self, channel, pcm, capture_ms): return []
        def flush(self): return []
    monkeypatch.setattr(module, 'ASRWorker', lambda path: ASRWorker(path, factory=SilentEngine))
    client, path = gateway
    token = client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin': 'http://localhost:8000'}, subprotocols=['verdict.' + token]) as ws:
        ws.send_json({'type': 'start', 'proto': 1, 'consent': True, 'sample_rate': 16000, 'channels': ['mic']})
        ready = ws.receive_json()
        assert ready['type'] == 'ready'
        ws.send_bytes(struct.pack('<BII', 0, 0, 0) + b'\x01\x00' * 1600)
        while True:
            event=ws.receive_json()
            if event['type']=='ack': break
        assert event == {'type': 'ack', 'channel': 0, 'sequence': 0, 'durable': True}
        with sqlite3.connect(path / 'receipts.db') as db:
            assert db.execute('SELECT length(pcm) FROM frames').fetchone()[0] == 3200
        ws.send_json({'type': 'stop'})
        while ws.receive_json()['type'] != 'stopped':
            pass
    with sqlite3.connect(path / 'receipts.db') as db:
        assert db.execute('SELECT state FROM sessions').fetchone()[0] == 'stopped'


def test_worker_events_are_delivered_and_final_is_persisted(gateway, monkeypatch):
    # Test-only scripted engine: exercises gateway wiring, not model quality.
    client, path = gateway
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    class ScriptedEngine:
        def __init__(self, model_dir): pass
        def accept(self, channel, pcm, capture_ms):
            return [{'type': 'transcript.partial', 'channel': channel, 'text': 'test fixture',
                     't_start_ms': capture_ms, 't_end_ms': capture_ms + 100}]
        def flush(self):
            return [{'type': 'transcript.final', 'channel': 0, 'text': 'test fixture',
                     't_start_ms': 0, 't_end_ms': 100}]
    monkeypatch.setattr(module, 'ASRWorker', lambda path: ASRWorker(path, factory=ScriptedEngine))
    token = client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin': 'http://localhost:8000'}, subprotocols=['verdict.' + token]) as ws:
        ws.send_json({'type': 'start', 'proto': 1, 'consent': True, 'sample_rate': 16000, 'channels': ['mic']})
        assert ws.receive_json()['type'] == 'ready'
        ws.send_bytes(struct.pack('<BII', 0, 0, 0) + b'\x00\x00' * 1600)
        ws.send_json({'type': 'stop'})
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event['type'] == 'stopped': break
        assert any(e['type'] == 'ack' for e in events)
        assert any(e['type'] == 'transcript.partial' for e in events)
        assert any(e['type'] == 'transcript.final' and e['line_id'].startswith('L') for e in events)
    with sqlite3.connect(path / 'receipts.db') as db:
        assert db.execute('SELECT text FROM lines').fetchone()[0] == 'test fixture'


def test_session_audio_requires_token_and_preserves_capture_gaps(gateway):
    client, path = gateway
    import receipts.app as module
    from receipts.audio import Frame
    from receipts.store import FrameStore
    store = FrameStore(path / 'receipts.db')
    session = store.start('fixture', True)
    store.append(session, Frame(0, 0, 0, b'\x01\x00' * 16))
    store.append(session, Frame(0, 1, 2, b'\x02\x00' * 16))
    store.add_line(session, {'channel': 0, 't_start_ms': 0, 't_end_ms': 3, 'text': 'fixture'})
    store.stop(session)
    store.close()
    url = f'/api/sessions/{session}/audio/0'
    assert client.get(url).status_code == 403
    headers = {'x-verdict-admin': module.TOKEN}
    assert client.get('/api/sessions', headers=headers).json()['sessions'][0]['id'] == session
    assert client.get(f'/api/sessions/{session}', headers=headers).json()['lines'][0]['text'] == 'fixture'
    result = client.get(url, headers=headers)
    assert result.status_code == 200
    assert result.content[:4] == b'RIFF'
    assert result.content[44:] == b'\x01\x00' * 16 + bytes(32) + b'\x02\x00' * 16
    partial = client.get(url, headers={**headers, 'range': 'bytes=40-50'})
    assert partial.status_code == 206
    assert partial.content == result.content[40:51]
    assert client.get(url, headers={**headers, 'range': 'bytes=999999-'}).status_code == 416
    assert result.headers['content-type'] == 'audio/wav'
    assert result.headers['content-length'] == str(len(result.content))
    assert result.headers['accept-ranges'] == 'bytes'
    from concurrent.futures import ThreadPoolExecutor
    ranges = ['bytes=0-43', 'bytes=44-', 'bytes=-10', 'bytes=90-999'] * 5
    def seek(value):
        return client.get(url, headers={**headers, 'range': value})
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(seek, ranges))
    for value, response in zip(ranges, responses):
        start, end = {'bytes=0-43': (0, 43), 'bytes=44-': (44, len(result.content)-1),
                      'bytes=-10': (len(result.content)-10, len(result.content)-1),
                      'bytes=90-999': (90, len(result.content)-1)}[value]
        assert response.status_code == 206
        assert response.headers['content-range'] == f'bytes {start}-{end}/{len(result.content)}'
        assert response.content == result.content[start:end+1]
    for invalid in ['bytes=-0', 'bytes=3-2', 'bytes=+1-2', 'bytes=0-1,3-4', 'bytes=140-']:
        response = seek(invalid)
        assert response.status_code == 416
        assert response.headers['content-range'] == f'bytes */{len(result.content)}'


def test_audio_disconnect_on_running_server_then_seek(gateway):
    import http.client
    import socket
    import threading
    import time
    import uvicorn
    import receipts.app as module
    from receipts.audio import Frame
    from receipts.store import FrameStore

    _, path = gateway
    store = FrameStore(path / 'receipts.db')
    session = store.start('disconnect fixture', True)
    store.append(session, Frame(0, 0, 0, b'\x01\x00' * 16))
    # A long sparse capture exercises cancellation without a large database.
    store.append(session, Frame(0, 1, 300000, b'\x02\x00' * 16))
    store.stop(session)
    store.close()
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(module.app, log_level='error', lifespan='off'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.02)
        assert server.started
        url = f'/api/sessions/{session}/audio/0'
        for _ in range(5):
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            conn.request('GET', url, headers={'Host': 'localhost:8000', 'X-Verdict-Admin': module.TOKEN})
            response = conn.getresponse()
            assert response.status == 200
            assert response.read(64).startswith(b'RIFF')
            conn.close()
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
        conn.request('GET', url, headers={'Host': 'localhost:8000', 'X-Verdict-Admin': module.TOKEN, 'Range': 'bytes=-32'})
        response = conn.getresponse()
        assert response.status == 206
        assert response.read() == b'\x02\x00' * 16
        conn.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        assert not thread.is_alive()


def test_interrupted_session_classification_and_recovery(gateway, monkeypatch):
    client, path = gateway
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    class Engine:
        def __init__(self, model_dir): pass
        def accept(self, channel, pcm, capture_ms): return []
        def flush(self): return []
    monkeypatch.setattr(module, 'ASRWorker', lambda model: ASRWorker(model, factory=Engine))
    headers = {'x-verdict-admin': module.TOKEN, 'origin': 'http://localhost:8000'}
    with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin': 'http://localhost:8000'}, subprotocols=['verdict.' + module.TOKEN]) as ws:
        ws.send_json({'type': 'start', 'proto': 1, 'title': 'isolated fixture', 'consent': True, 'sample_rate': 16000, 'channels': ['mic']})
        session = ws.receive_json()['session_id']
        assert client.get('/api/sessions', headers=headers).json()['sessions'][0]['state'] == 'recording'
        assert client.post(f'/api/sessions/{session}/recover', headers=headers).status_code == 409
        ws.send_bytes(struct.pack('<BII', 0, 0, 0) + b'\x01\x00' * 16)
        while ws.receive_json()['type'] != 'ack': pass
    assert client.get(f'/api/sessions/{session}', headers=headers).json()['state'] == 'interrupted'
    assert client.get(f'/api/sessions/{session}/audio/0', headers=headers).content[44:] == b'\x01\x00' * 16
    assert client.post(f'/api/sessions/{session}/recover', headers=headers).json()['transcription'] == 'incomplete'
    detail = client.get(f'/api/sessions/{session}', headers=headers).json()
    assert detail['state'] == 'stopped'
    assert detail['transcript_coverage'] == 'incomplete'
    assert client.post(f'/api/sessions/{session}/recover', headers=headers).status_code == 409


@pytest.mark.parametrize('engine', ['whisper', 'zipformer'])
def test_recognition_settings_reach_selected_worker(gateway, monkeypatch, engine):
    client, _ = gateway
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    calls = []
    class Engine:
        def __init__(self, path): pass
        def accept(self, channel, pcm, capture_ms): return []
        def flush(self): return []
    def whisper(path, vocabulary, interval, language='en'):
        calls.append(('whisper', vocabulary, interval))
        return ASRWorker(path, factory=Engine)
    def zipformer(path):
        calls.append(('zipformer',))
        return ASRWorker(path, factory=Engine)
    monkeypatch.setattr(module, 'WhisperProcessWorker', whisper)
    monkeypatch.setattr(module, 'ASRWorker', zipformer)
    token = client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin': 'http://localhost:8000'}, subprotocols=['verdict.' + token]) as ws:
        ws.send_json({'type':'start', 'proto':1, 'consent':True, 'sample_rate':16000, 'channels':['mic'], 'speech_engine':engine, 'vocabulary':'Acme, Priya', 'update_seconds':1.25})
        assert ws.receive_json()['engine'] == engine
        ws.send_json({'type':'stop'})
        while ws.receive_json()['type'] != 'stopped': pass
    assert calls == ([('whisper', 'Acme, Priya', 1.25)] if engine == 'whisper' else [('zipformer',)])

def test_review_and_sharing_management_are_admin_scoped(gateway):
    client, path = gateway
    import receipts.app as module
    from receipts.store import FrameStore
    store=FrameStore(path/'receipts.db')
    session=store.start('Example',True); store.stop(session)
    version=store.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':500,'text':'We will ship.'}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    claim={'kind':'decision','status':'accepted','text':'Ship','citations':[{'line_id':line,'start_char':0,'end_char':13,'quote':'We will ship.'}]}
    with store.db:
        store.save_canonical_events(session,version,[claim])
        store.db.execute("INSERT INTO notes_jobs VALUES (?, 'ready', '[]', NULL)",(session,))
    store.close()
    headers={'x-verdict-admin':module.TOKEN,'origin':'http://localhost:8000'}
    eligibility=f'/api/sessions/{session}/share-eligibility?version_id={version}'
    assert client.get(eligibility).status_code==403
    assert client.get(eligibility,headers=headers).json()['eligible'] is False
    assert client.post(f'/api/sessions/{session}/shares',json={'version_id':version,'hours':1},headers=headers).status_code==422
    url=f"/api/sessions/{session}/events/{claim['id']}/review"
    data={'action':'approve','expected_state':'unreviewed','correction':{}}
    assert client.post(url,json=data,headers={'origin':'http://localhost:8000'}).status_code==403
    assert client.post(url,json=data,headers=headers).status_code==200
    assert client.post(url,json=data,headers=headers).status_code==409
    assert client.get('/api/entities',headers=headers).json()['entities'][0]['status']=='confirmed'
    assert client.get(eligibility,headers=headers).json()['reviewed_records']==1
    created=client.post(f'/api/sessions/{session}/shares',json={'version_id':version,'hours':1},headers=headers)
    assert created.status_code==200
    share=created.json()
    assert 'token' not in client.get(f'/api/sessions/{session}/shares',headers=headers).text
    assert client.post(f"/api/sessions/{session}/shares/{share['id']}/revoke",headers=headers).status_code==200


def test_manual_speaker_mapping_keeps_immutable_source(gateway):
    client,path=gateway
    import receipts.app as module
    from receipts.store import FrameStore
    store=FrameStore(path/'receipts.db');session=store.start('fixture',True);store.stop(session)
    label='Speaker 1 (microphone, anonymous)'
    version=store.create_version(session,'speaker-diarization',[{'channel':0,'start_ms':0,'end_ms':100,'text':'first','speaker':label},{'channel':0,'start_ms':100,'end_ms':200,'text':'second','speaker':label}]);store.close()
    headers={'x-verdict-admin':module.TOKEN,'origin':'http://localhost:8000'}
    body={'version_id':version,'original_label':label,'display_name':'Person A'}
    response=client.post(f'/api/sessions/{session}/speakers/rename',json=body,headers=headers)
    assert response.status_code==200
    assert client.post(f'/api/sessions/{session}/speakers/rename',json=body,headers=headers).status_code==409
    store=FrameStore(path/'receipts.db');new_version=response.json()['version_id']
    assert store.db.execute('SELECT DISTINCT speaker FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]==label
    assert store.db.execute('SELECT DISTINCT speaker FROM revision_lines WHERE version_id=?',(new_version,)).fetchone()[0]=='Person A'
    assert store.db.execute('SELECT input_version,output_version FROM speaker_label_mappings').fetchone()==(version,new_version)
    store.close()


def test_library_metadata_reports_actual_sources_and_pending_review(gateway):
    client,path=gateway
    import receipts.app as module
    from receipts.store import FrameStore
    from receipts.audio import Frame
    store=FrameStore(path/'receipts.db'); session=store.start('Library test',True)
    store.append(session,Frame(0,0,0,b'\x00\x00'*160)); store.append(session,Frame(1,0,0,b'\x00\x00'*160));store.stop(session)
    version=store.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':'We chose the plan.'}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    claim={'kind':'decision','status':'accepted','text':'Choose the plan','citations':[{'line_id':line,'start_char':0,'end_char':18,'quote':'We chose the plan.'}]}
    with store.db:
        store.save_canonical_events(session,version,[claim])
        store.db.execute("INSERT INTO notes_jobs VALUES (?, 'ready', '[]', NULL)",(session,))
    store.close()
    headers={'x-verdict-admin':module.TOKEN,'origin':'http://localhost:8000'}
    response=client.get('/api/sessions',headers=headers)
    assert response.status_code==200
    result=next(s for s in response.json()['sessions'] if s['id']==session)
    assert result['channels']==[0,1] and result['notes_state']=='ready' and result['review_state']=='pending'
    assert result['duration_ms']==10


def test_audio_cookie_is_restricted_to_same_origin_media(gateway):
    client, path = gateway
    from receipts.audio import Frame
    from receipts.store import FrameStore
    store = FrameStore(path / 'receipts.db')
    session = store.start('isolated audio fixture', True)
    store.append(session, Frame(0, 0, 0, b'\x00\x00' * 160))
    store.stop(session)
    store.close()
    url = f'/api/sessions/{session}/audio/0'
    assert client.get(url, headers={'sec-fetch-site': 'same-origin'}).status_code == 403
    response = client.get('/api/bootstrap')
    assert 'HttpOnly' in response.headers['set-cookie'] and 'SameSite=strict' in response.headers['set-cookie']
    assert client.get(url, headers={'sec-fetch-site': 'cross-site'}).status_code == 403
    result = client.get(url, headers={'sec-fetch-site': 'same-origin', 'range': 'bytes=0-15'})
    assert result.status_code == 206 and result.content[:4] == b'RIFF'
    assert client.get('/api/sessions', headers={'sec-fetch-site': 'same-origin'}).status_code == 403


def test_highlight_persists_at_acknowledged_audio_position(gateway, monkeypatch):
    client, path = gateway
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    class SilentEngine:
        def __init__(self, model_dir): pass
        def accept(self, channel, pcm, capture_ms): return []
        def flush(self): return []
    monkeypatch.setattr(module, 'ASRWorker', lambda path: ASRWorker(path, factory=SilentEngine))
    token=client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin':'http://localhost:8000'}, subprotocols=['verdict.'+token]) as ws:
        ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['mic']})
        session=ws.receive_json()['session_id']
        ws.send_bytes(struct.pack('<BII',0,0,0)+b'\0\0'*1600)
        while ws.receive_json()['type']!='ack': pass
        ws.send_json({'type':'highlight','capture_ms':900})
        while True:
            event=ws.receive_json()
            if event['type']=='highlight.status': break
        assert event['state']=='saved' and event['capture_ms']==100
        ws.send_json({'type':'stop'})
        while ws.receive_json()['type']!='stopped': pass
    result=client.get('/api/sessions/'+session,headers={'x-verdict-admin':token})
    assert result.json()['highlights'][0]['capture_ms']==100


@pytest.mark.parametrize('fallback,cpu_success',[(False,False),(True,True),(True,False)])
def test_fallback_selection_journals_and_reports(gateway, monkeypatch, fallback, cpu_success):
    client,path=gateway
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    calls=[]
    class GPUFailure:
        def __init__(self,path): calls.append('gpu');raise RuntimeError('GPU admission denied')
    class CPU:
        def __init__(self,path):
            calls.append('cpu')
            if not cpu_success: raise RuntimeError('CPU admission denied')
        def accept(self,channel,pcm,capture_ms): return []
        def flush(self): return []
    monkeypatch.setattr(module,'WhisperProcessWorker',lambda *args:ASRWorker(args[0],factory=GPUFailure))
    monkeypatch.setattr(module,'ASRWorker',lambda path:ASRWorker(path,factory=CPU))
    token=client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record',headers={'origin':'http://localhost:8000'},subprotocols=['verdict.'+token]) as ws:
        ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['mic'],'speech_engine':'whisper','cpu_fallback':fallback})
        ready=ws.receive_json();session=ready['session_id'];status=ws.receive_json()
        assert status['state']==('ready' if fallback and cpu_success else 'unavailable')
        assert 'GPU admission denied' in status['reason']
        if fallback and cpu_success: assert status['engine']=='zipformer'
        ws.send_bytes(struct.pack('<BII',0,0,0)+b'\x01\x00'*1600)
        while ws.receive_json()['type']!='ack': pass
        ws.send_json({'type':'stop'})
        while ws.receive_json()['type']!='stopped': pass
    assert calls==(['gpu','cpu'] if fallback else ['gpu'])
    with sqlite3.connect(path/'receipts.db') as db:
        requested,actual,enabled,failures=db.execute('SELECT requested_engine,actual_engine,cpu_fallback_enabled,failures_json FROM speech_selection WHERE session_id=?',(session,)).fetchone()
        assert requested=='whisper' and enabled==int(fallback)
        assert actual==('zipformer' if fallback and cpu_success else None)
        assert 'GPU admission denied' in failures
        assert db.execute('SELECT length(pcm) FROM frames WHERE session_id=?',(session,)).fetchone()[0]==3200


def test_non_english_fallback_is_skipped_and_selected_language_saved(gateway,monkeypatch):
    client,path=gateway
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    calls=[]
    class Failed:
        def __init__(self,path): raise RuntimeError('GPU denied')
    monkeypatch.setattr(module,'WhisperProcessWorker',lambda *args:(calls.append(args[-1]),ASRWorker(args[0],factory=Failed))[1])
    monkeypatch.setattr(module,'ASRWorker',lambda path:pytest.fail('English-only fallback must not start'))
    token=client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record',headers={'origin':'http://localhost:8000'},subprotocols=['verdict.'+token]) as ws:
        ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['mic'],'speech_engine':'whisper','cpu_fallback':True,'language':'hi'})
        session=ws.receive_json()['session_id'];status=ws.receive_json()
        assert status['state']=='unavailable' and 'English-only' in status['reason']
        ws.send_json({'type':'stop'})
        while ws.receive_json()['type']!='stopped': pass
    assert calls==['hi']
    with sqlite3.connect(path/'receipts.db') as db:
        assert db.execute('SELECT selected FROM speech_languages WHERE session_id=?',(session,)).fetchone()[0]=='hi'


def test_zipformer_rejects_incompatible_language_before_creating_session(gateway):
    client,path=gateway;token=client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record',headers={'origin':'http://localhost:8000'},subprotocols=['verdict.'+token]) as ws:
        ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['mic'],'speech_engine':'zipformer','language':'hi'})
        assert ws.receive_json()['type']=='error'
    with sqlite3.connect(path/'receipts.db') as db:
        assert db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]==0


def test_journal_coverage_reports_saved_intervals_and_gaps(tmp_path):
    from receipts.store import FrameStore
    from receipts.audio import Frame
    store=FrameStore(tmp_path/'journal.db');sid=store.start('fixture',True)
    store.append(sid,Frame(0,0,0,b'\0\0'*1600))
    store.append(sid,Frame(0,1,250,b'\0\0'*1600))
    store.append(sid,Frame(1,0,20,b'\0\0'*1600))
    summary=store.journal_coverage(sid)
    assert summary[0]['last_sequence']==1 and summary[0]['end_ms']==350
    assert summary[0]['gaps']==[{'start_ms':100,'end_ms':250}]
    assert summary[1]['start_ms']==20 and summary[1]['gap_count']==0
    store.close()


def test_runtime_speech_failure_is_persisted_and_audio_kept(gateway,monkeypatch):
    client,path=gateway
    import receipts.app as module
    from receipts.asr_worker import ASRWorker
    class Broken:
        def __init__(self,path): pass
        def accept(self,*args): raise RuntimeError('fixture worker failed')
        def flush(self): return []
    monkeypatch.setattr(module,'ASRWorker',lambda path:ASRWorker(path,factory=Broken))
    token=client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record',headers={'origin':'http://localhost:8000'},subprotocols=['verdict.'+token]) as ws:
        ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['mic'],'speech_engine':'zipformer'})
        sid=ws.receive_json()['session_id'];assert ws.receive_json()['state']=='ready'
        ws.send_bytes(struct.pack('<BII',0,0,0)+b'\0\0'*1600)
        seen=[]
        while not any(x.get('state')=='unavailable' for x in seen): seen.append(ws.receive_json())
        ws.send_json({'type':'stop'})
        while ws.receive_json()['type']!='stopped': pass
    with sqlite3.connect(path/'receipts.db') as db:
        assert 'fixture worker failed' in db.execute('SELECT failures_json FROM speech_selection WHERE session_id=?',(sid,)).fetchone()[0]
        assert db.execute('SELECT length(pcm) FROM frames WHERE session_id=?',(sid,)).fetchone()[0]==3200


def test_attended_session_and_three_private_companions(gateway,monkeypatch):
    client,path=gateway
    import receipts.app as module
    import receipts.companion as companion
    from receipts.asr_worker import ASRWorker
    from receipts.store import FrameStore
    class Silent:
        def __init__(self,path): pass
        def accept(self,*args): return []
        def flush(self): return []
    monkeypatch.setattr(module,'ASRWorker',lambda path:ASRWorker(path,factory=Silent))
    monkeypatch.setattr(companion,'DATA',path)
    token=client.get('/api/bootstrap').json()['token'];admin={'x-verdict-admin':token,'origin':'http://localhost:8000'}
    url='https://zoom.us/j/123456789?pwd=privatepass'
    with client.websocket_connect('ws://localhost:8000/ws/record',headers={'origin':'http://localhost:8000'},subprotocols=['verdict.'+token]) as ws, TestClient(companion.app) as guest:
        ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['tab'],'speech_engine':'zipformer','meeting_url':url,'operator_admitted':True,'participant_notice':True})
        sid=ws.receive_json()['session_id'];assert ws.receive_json()['state']=='ready'
        ws.send_bytes(struct.pack('<BII',1,0,0)+b'\0\0'*1600)
        while ws.receive_json()['type']!='ack':pass
        store=FrameStore(path/'receipts.db');store.add_line(sid,{'channel':1,'t_start_ms':0,'t_end_ms':100,'text':'We discussed the release plan.'});store.close()
        root=f'/api/sessions/{sid}/companion'
        assert client.post(root+'/access',json={'enabled':True},headers=admin).status_code==422
        assert client.post(root+'/access',json={'enabled':True,'notice_confirmed':True},headers=admin).status_code==200
        guests=[]
        for name,scope in [('A','full'),('B','from_entry'),('Late','full')]:
            result=client.post(root+'/invitations',json={'name':name,'scope':scope,'minutes':30},headers=admin)
            assert result.status_code==200
            redeemed=guest.post('/companion/redeem',json={'token':result.json()['token'],'name':name})
            guests.append({'authorization':'Bearer '+redeemed.json()['session_token']})
        a,b,late=guests
        pending=client.post(root+'/invitations',json={'name':'Unused','scope':'full','minutes':30},headers=admin).json()
        assert client.post(root+'/invitations/'+pending['invitation_id']+'/revoke',json={},headers=admin).status_code==200
        assert guest.post('/companion/redeem',json={'token':pending['token'],'name':'Unused'}).status_code==403
        catch=guest.post('/companion/questions',headers=late,json={'question':'Catch me up','period':'before_entry'}).json()
        assert catch['sources'][0]['quote']=='We discussed the release plan.'
        assert guest.get('/companion/state',headers=b).json()['lines']==[]
        guest.post('/companion/questions',headers=a,json={'question':'Private question about release'})
        assert guest.get('/companion/questions',headers=b).json()['questions']==[]
        assert guest.get('/api/bootstrap',headers=a).status_code==404
        members=client.get(root+'/participants',headers=admin).json()['participants']
        person_b=next(x['id'] for x in members if x['display_name']=='B')
        assert client.post(root+'/participants/'+person_b+'/revoke',json={},headers=admin).status_code==200
        assert guest.get('/companion/state',headers=b).status_code==403
        assert guest.get('/companion/state',headers=a).status_code==200
        ws.send_json({'type':'stop'})
        while ws.receive_json()['type']!='stopped':pass
        assert guest.get('/companion/state',headers=a).status_code==403
    db=sqlite3.connect(path/'receipts.db')
    row=db.execute('SELECT provider,mode,admission_confirmed,notice_confirmed,companion_enabled FROM meeting_participation WHERE session_id=?',(sid,)).fetchone()
    assert row==('Zoom','attended',1,1,0)
    assert 'privatepass' not in repr(row)
    assert db.execute('SELECT COUNT(*) FROM companion_questions WHERE session_id=?',(sid,)).fetchone()[0]==2
    db.close()


def test_companion_address_check_rejects_remote_destinations(gateway,monkeypatch):
    client,_=gateway
    import receipts.app as module
    from types import SimpleNamespace
    monkeypatch.setattr(module.psutil,'net_if_addrs',lambda:{'loopback':[SimpleNamespace(address='127.0.0.1')]})
    class Response:
        status_code=200
        def json(self): return {'service':'verdict-companion'}
    calls=[]
    class LocalClient:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def get(self,url):calls.append(url);return Response()
    monkeypatch.setattr(module.httpx,'AsyncClient',LocalClient)
    token=client.get('/api/bootstrap').json()['token'];headers={'x-verdict-admin':token,'origin':'http://localhost:8000'}
    assert client.post('/api/companion/check',json={'origin':'http://192.0.2.1:8766'},headers=headers).status_code==422
    assert client.post('/api/companion/check',json={'origin':'http://127.0.0.1:8000'},headers=headers).status_code==422
    assert client.post('/api/companion/check',json={'origin':'http://127.0.0.1:8766'},headers=headers).json()['available'] is True
    assert calls==['http://127.0.0.1:8766/companion/health']


def test_attended_session_requires_notice_and_admission(gateway):
    client,path=gateway;token=client.get('/api/bootstrap').json()['token']
    assert client.post('/api/meeting-target',json={'url':'https://meet.google.com/abc-defg-hij'},headers={'origin':'http://localhost:8000'}).status_code==403
    for admitted,notice in [(False,True),(True,False)]:
        with client.websocket_connect('ws://localhost:8000/ws/record',headers={'origin':'http://localhost:8000'},subprotocols=['verdict.'+token]) as ws:
            ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['tab'],'speech_engine':'zipformer','meeting_url':'https://meet.google.com/abc-defg-hij','operator_admitted':admitted,'participant_notice':notice})
            assert ws.receive_json()['type']=='error'
    with sqlite3.connect(path/'receipts.db') as db: assert db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]==0


def test_deepgram_requires_explicit_consent_and_never_exposes_key(gateway, monkeypatch):
    client,_=gateway; token=client.get('/api/bootstrap').json()['token']
    monkeypatch.setenv('DEEPGRAM_API_KEY','test-secret-should-not-appear')
    headers={'origin':'http://localhost:8000','x-verdict-admin':token}
    response=client.get('/api/speech-status',headers=headers)
    assert response.json()['deepgram_configured'] and 'test-secret' not in response.text
    response=client.post('/api/sessions/fixture/deepgram-refine',headers=headers,json={'version_id':'fixture','consent':False})
    assert response.status_code==403 and 'test-secret' not in response.text
    with client.websocket_connect('ws://localhost:8000/ws/record',headers={'origin':'http://localhost:8000'},subprotocols=['verdict.'+token]) as ws:
        ws.send_json({'type':'start','proto':1,'consent':True,'sample_rate':16000,'channels':['mic'],'speech_engine':'deepgram'})
        assert ws.receive_json()['type']=='error'


def test_deepgram_batch_creates_immutable_revision(gateway,monkeypatch):
    client,path=gateway
    import receipts.app as module
    from receipts.store import FrameStore
    from receipts.audio import Frame
    store=FrameStore(path/'receipts.db'); meeting=store.start('Fixture',True)
    store.append(meeting,Frame.parse(struct.pack('<BII',0,0,0)+b'\0\0'*1600)); store.stop(meeting)
    version=store.create_version(meeting,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':'Old fixture'}]);store.close()
    seen=[]
    class Client:
        def __init__(self,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def post(self,url,**kwargs):
            seen.append(kwargs)
            class Response:
                status_code=200
                def json(self): return {'results':{'channels':[{'alternatives':[{'transcript':'New fixture','words':[{'word':'New','start':0,'end':0.05,'speaker':0},{'word':'fixture','start':0.05,'end':0.1,'speaker':0}]}]}]}}
            return Response()
    monkeypatch.setenv('DEEPGRAM_API_KEY','secret-fixture');monkeypatch.setattr(module.httpx,'AsyncClient',Client)
    token=client.get('/api/bootstrap').json()['token'];headers={'origin':'http://localhost:8000','x-verdict-admin':token}
    result=client.post(f'/api/sessions/{meeting}/deepgram-refine',headers=headers,json={'version_id':version,'consent':True})
    assert result.status_code==200 and result.json()['version_id']!=version
    assert seen[0]['content'].startswith(b'RIFF') and ('mip_opt_out','true') in seen[0]['params']
    with sqlite3.connect(path/'receipts.db') as db:
        assert db.execute('select count(*) from transcript_versions where session_id=?',(meeting,)).fetchone()[0]==2
        assert db.execute('select text from revision_lines where version_id=?',(version,)).fetchone()[0]=='Old fixture'
