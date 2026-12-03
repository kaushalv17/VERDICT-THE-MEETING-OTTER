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


def test_frame_commit_ack_and_stop(gateway):
    client, path = gateway
    token = client.get('/api/bootstrap').json()['token']
    with client.websocket_connect('ws://localhost:8000/ws/record', headers={'origin': 'http://localhost:8000'}, subprotocols=['verdict.' + token]) as ws:
        ws.send_json({'type': 'start', 'proto': 1, 'consent': True, 'sample_rate': 16000, 'channels': ['mic']})
        ready = ws.receive_json()
        assert ready['type'] == 'ready'
        ws.send_bytes(struct.pack('<BII', 0, 0, 0) + b'\x01\x00' * 1600)
        assert ws.receive_json() == {'type': 'ack', 'channel': 0, 'sequence': 0, 'durable': True}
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
    def whisper(path, vocabulary, interval):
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
    url=f"/api/sessions/{session}/events/{claim['id']}/review"
    data={'action':'approve','expected_state':'unreviewed','correction':{}}
    assert client.post(url,json=data,headers={'origin':'http://localhost:8000'}).status_code==403
    assert client.post(url,json=data,headers=headers).status_code==200
    assert client.post(url,json=data,headers=headers).status_code==409
    assert client.get('/api/entities',headers=headers).json()['entities'][0]['status']=='confirmed'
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
