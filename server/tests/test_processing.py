import json
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts import asr
from receipts.store import FrameStore
from receipts.evidence import Citation


def test_asr_admission_checks_ram_and_commit(tmp_path, monkeypatch):
    suffix = 'epoch-99-avg-1-chunk-16-left-128'
    for name in ['tokens.txt', f'encoder-{suffix}.int8.onnx', f'decoder-{suffix}.onnx', f'joiner-{suffix}.int8.onnx']:
        (tmp_path / name).touch()
    monkeypatch.setattr(asr.psutil, 'virtual_memory', lambda: SimpleNamespace(available=2 * 1024**3))
    monkeypatch.setattr(asr, 'commit_headroom', lambda: 0)
    with pytest.raises(RuntimeError, match='commit headroom'):
        asr.SherpaStreaming(tmp_path)
    monkeypatch.setattr(asr, 'commit_headroom', lambda: 2 * 1024**3)
    monkeypatch.setattr(asr.psutil, 'virtual_memory', lambda: SimpleNamespace(available=0))
    with pytest.raises(RuntimeError, match='available RAM'):
        asr.SherpaStreaming(tmp_path)


@pytest.mark.asyncio
async def test_notes_job_persists_windows_and_unloads(tmp_path, monkeypatch):
    path = tmp_path
    import receipts.app as app
    monkeypatch.setattr(app, "DATA", path)
    monkeypatch.setattr(app, "recording_active", False)
    monkeypatch.setattr(app, "active_worker", None)
    store = FrameStore(path / 'receipts.db')
    session = store.start('test', True)
    for n in range(2):
        store.add_line(session, {'channel': 0, 't_start_ms': n * 100, 't_end_ms': n * 100 + 99, 'text': 'x' * 2000})
    store.stop(session)
    with store.db:
        store.db.execute("INSERT INTO transcript_coverage VALUES (?, 'finished')", (session,))
    store.close()
    monkeypatch.setattr(app, 'assemble_windows', lambda lines: [[line] for line in lines])
    calls = []
    async def fake_extract(lines, *, client, diagnostics):
        calls.append(lines[0].line_id)
        return [{'kind': 'fact', 'status': 'open', 'text': 'review', 'citation': Citation(lines[0].line_id, 1, 0, 1, 'x'), 'citations': [Citation(lines[0].line_id, 1, 0, 1, 'x')], 'citation_valid': True, 'semantic_review_status': 'review_required', 'human_review_status': 'unreviewed'}]
    class Client:
        def __init__(self, **kwargs): pass
        async def post(self, path, json): calls.append(json['keep_alive'])
        async def aclose(self): pass
    monkeypatch.setattr(app, 'extract', fake_extract)
    monkeypatch.setattr(app.httpx, 'AsyncClient', Client)
    await app.process_notes(session)
    store = FrameStore(path / 'receipts.db')
    state, result = store.db.execute('SELECT state,result_json FROM notes_jobs WHERE session_id=?', (session,)).fetchone()
    store.close()
    assert state == 'ready' and len(json.loads(result)) == 2
    assert len(calls) == 3 and calls[-1] == 0 and all(len(item) == 32 for item in calls[:2]) and calls[0] != calls[1]


def test_revision_history_and_notes_invalidation(tmp_path):
    store = FrameStore(tmp_path / 'db.sqlite')
    session = store.start('test', True)
    store.add_line(session, {'channel': 0, 't_start_ms': 0, 't_end_ms': 500, 'text': 'original'})
    store.stop(session)
    original = store.ensure_live_version(session)
    with store.db:
        store.db.execute("INSERT INTO notes_jobs VALUES (?, 'ready', '[]', NULL)", (session,))
    changed = store.create_version(session, 'manual', [{'channel':0, 'start_ms':0, 'end_ms':500, 'text':'corrected', 'speaker':'A'}])
    rows = store.db.execute('SELECT version_id,id,text FROM revision_lines ORDER BY rowid').fetchall()
    assert [r[2] for r in rows] == ['original', 'corrected']
    assert rows[0][1] != rows[1][1] and original != changed
    assert store.db.execute('SELECT version_id FROM transcript_selection').fetchone()[0] == changed
    assert store.db.execute('SELECT state FROM notes_jobs').fetchone()[0] == 'stale'
    store.close()

@pytest.mark.asyncio
async def test_refinement_promotes_audio_segments_and_preserves_live(tmp_path, monkeypatch):
    import receipts.app as app
    monkeypatch.setattr(app, 'DATA', tmp_path)
    monkeypatch.setattr(app, 'ROOT', tmp_path)
    monkeypatch.setattr(app, 'recording_active', False)
    monkeypatch.setattr(app, 'active_worker', None)
    model = tmp_path / 'models' / 'faster-whisper-small'
    model.mkdir(parents=True)
    for name in ('model.bin', 'config.json', 'tokenizer.json'):
        (model / name).touch()
    store = FrameStore(tmp_path / 'receipts.db')
    session = store.start('test', True)
    store.add_line(session, {'channel':0, 't_start_ms':0, 't_end_ms':1000, 'text':'live'})
    store.stop(session)
    store.close()
    class Process:
        returncode = 0
        async def communicate(self):
            return json.dumps([{'channel':0, 'start_ms':100, 'end_ms':900, 'text':'refined'}]).encode(), b''
    async def start(*args, **kwargs): return Process()
    monkeypatch.setattr(app.asyncio, 'create_subprocess_exec', start)
    await app.process_refinement(session)
    store = FrameStore(tmp_path / 'receipts.db')
    assert store.db.execute('SELECT source FROM transcript_versions ORDER BY rowid').fetchall() == [('live',), ('whisper-small',)]
    assert store.db.execute('SELECT text FROM revision_lines ORDER BY rowid').fetchall() == [('live',), ('refined',)]
    assert store.db.execute('SELECT state FROM refinement_jobs').fetchone()[0] == 'ready'
    store.close()


def test_cuda_runtime_discovery_checks_every_library_and_retains_handle(tmp_path, monkeypatch):
    from receipts import refine_worker
    cuda = tmp_path / 'project path with spaces' / 'runtime' / 'cuda12'
    cuda.mkdir(parents=True)
    with pytest.raises(RuntimeError, match='cublas64_12.dll'):
        refine_worker.configure_cuda(cuda)
    for name in refine_worker.CUDA_DLLS:
        (cuda / name).touch()
    handle = object()
    monkeypatch.setattr(refine_worker.os, 'add_dll_directory', lambda path: handle, raising=False)
    monkeypatch.setenv('PATH', 'existing')
    refine_worker.configure_cuda(cuda)
    assert refine_worker._dll_handles[-1] is handle
    assert refine_worker.os.environ['PATH'].split(refine_worker.os.pathsep)[0] == str(cuda)
    assert refine_worker.os.environ['VERDICT_CUDA_DLL_DIR'] == str(cuda)


def test_refinement_admission_denies_memory_and_gpu_pressure(monkeypatch):
    from receipts import refine_worker
    monkeypatch.setattr(refine_worker.psutil, 'virtual_memory', lambda: SimpleNamespace(available=100))
    monkeypatch.setattr(refine_worker, 'commit_headroom', lambda: 8 * 1024**3)
    with pytest.raises(RuntimeError, match='admission denied'):
        refine_worker.admit('cuda')
    monkeypatch.setattr(refine_worker.psutil, 'virtual_memory', lambda: SimpleNamespace(available=8 * 1024**3))
    monkeypatch.setattr(refine_worker.subprocess, 'run', lambda *a, **kw: SimpleNamespace(stdout='100\n'))
    with pytest.raises(RuntimeError, match='GPU memory'):
        refine_worker.admit('cuda')


@pytest.mark.asyncio
async def test_failed_refinement_does_not_start_notes(tmp_path, monkeypatch):
    import receipts.app as app
    monkeypatch.setattr(app, 'DATA', tmp_path)
    store = FrameStore(tmp_path / 'receipts.db')
    session = store.start('test', True)
    store.stop(session)
    store.close()
    class Thread:
        def join(self, timeout): pass
    async def fail(session_id, **kwargs):
        store = FrameStore(tmp_path / 'receipts.db')
        with store.db:
            store.db.execute("INSERT INTO refinement_jobs VALUES (?, 'failed', 'failure')", (session_id,))
        store.close()
    async def notes(session_id):
        raise AssertionError('notes must not run after failed refinement')
    monkeypatch.setattr(app, 'process_refinement', fail)
    monkeypatch.setattr(app, 'process_notes', notes)
    await app.process_after_stop(session, SimpleNamespace(thread=Thread()))


def test_canonical_event_regeneration_keeps_id_and_review_separate(tmp_path):
    store = FrameStore(tmp_path / 'events.sqlite')
    session = store.start('test', True)
    store.add_line(session, {'channel': 0, 't_start_ms': 0, 't_end_ms': 100, 'text': 'We may consider it.'})
    store.stop(session)
    version = store.ensure_live_version(session)
    line = store.db.execute('SELECT id FROM revision_lines WHERE version_id=?', (version,)).fetchone()[0]
    claim = {'kind': 'proposal', 'text': 'Consider it', 'citations': [{'line_id': line, 'revision': 1, 'start_char': 0, 'end_char': 19, 'quote': 'We may consider it.'}]}
    with store.db:
        store.save_canonical_events(session, version, [claim])
    first = store.canonical_events(session, version)[0]
    assert first['human_review_status'] == 'unreviewed'
    with store.db:
        store.save_canonical_events(session, version, [claim])
    assert store.canonical_events(session, version)[0]['id'] == first['id']
    with store.db:
        store.save_canonical_events(session, version, [])
    assert store.canonical_events(session, version) == []
    store.close()


@pytest.mark.asyncio
async def test_persistent_pipeline_skips_missing_optional_models_and_finishes(tmp_path,monkeypatch):
    import receipts.app as app
    from receipts.audio import Frame
    from receipts import jobs
    monkeypatch.setattr(app,'DATA',tmp_path);monkeypatch.setattr(app,'ROOT',tmp_path)
    monkeypatch.setattr(app,'recording_active',False);monkeypatch.setattr(app,'active_worker',None)
    store=FrameStore(tmp_path/'receipts.db');session=store.start('fixture',True)
    store.append(session,Frame(0,0,0,b'\x00\x00'*1600));store.add_line(session,{'channel':0,'t_start_ms':0,'t_end_ms':100,'text':'speech'});store.stop(session)
    with store.db:
        store.db.execute("INSERT INTO transcript_coverage VALUES (?,'finished')",(session,))
        jobs.queue_pipeline(store.db,session,True)
    store.close()
    calls=[]
    async def refine(session_id,**kwargs):
        calls.append('refine');s=FrameStore(tmp_path/'receipts.db')
        s.create_version(session_id,'whisper-small',[{'channel':0,'start_ms':0,'end_ms':100,'text':'refined'}])
        with s.db:s.db.execute("INSERT OR REPLACE INTO refinement_jobs VALUES (?,'ready',NULL)",(session_id,))
        s.close()
    async def notes(session_id):
        calls.append('notes');s=FrameStore(tmp_path/'receipts.db')
        with s.db:s.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?,'ready','[]',NULL)",(session_id,))
        s.close()
    monkeypatch.setattr(app,'process_refinement',refine);monkeypatch.setattr(app,'process_notes',notes)
    await app.process_after_stop(session,None)
    store=FrameStore(tmp_path/'receipts.db');pipeline=jobs.pipeline(store.db,session)
    assert calls==['refine','notes'] and pipeline['state']=='review_required'
    assert any(x['stage']=='diarization' and x['state']=='skipped' and 'unavailable' in x['detail'] for x in pipeline['steps'])
    store.close()


def test_pipeline_duplicate_and_revision_guard(tmp_path):
    from receipts import jobs
    store=FrameStore(tmp_path/'receipts.db');session=store.start('fixture',True);store.stop(session)
    first=store.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':'first'}])
    with store.db: jobs.queue_pipeline(store.db,session)
    with pytest.raises(ValueError):
        with store.db: jobs.queue_pipeline(store.db,session)
    store.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':'corrected'}])
    with pytest.raises(ValueError,match='Transcript changed'):
        store.create_version(session,'whisper-small',[{'channel':0,'start_ms':0,'end_ms':100,'text':'stale'}],expected_selection=first)
    assert store.db.execute('SELECT COUNT(*) FROM transcript_versions').fetchone()[0]==2
    store.close()


@pytest.mark.asyncio
async def test_restart_marks_pipeline_interrupted(tmp_path,monkeypatch):
    import receipts.app as app
    from receipts import jobs
    monkeypatch.setattr(app,'DATA',tmp_path)
    store=FrameStore(tmp_path/'receipts.db');session=store.start('fixture',True);store.stop(session)
    with store.db: jobs.queue_pipeline(store.db,session)
    store.close();await app.recover_interrupted_jobs()
    store=FrameStore(tmp_path/'receipts.db');p=jobs.pipeline(store.db,session)
    assert p['state']=='failed' and 'explicit retry' in p['error']
    with store.db: jobs.queue_pipeline(store.db,session)
    store.close()


@pytest.mark.asyncio
async def test_restart_releases_orphaned_attempt_without_mutating_audio(tmp_path,monkeypatch):
    import receipts.app as app
    from receipts.audio import Frame
    from receipts import jobs
    monkeypatch.setattr(app,'DATA',tmp_path)
    store=FrameStore(tmp_path/'receipts.db');session=store.start('Interrupted',True)
    store.append(session,Frame(0,0,0,b'\x01\x00'*16))
    with store.db:
        store.db.execute("INSERT INTO processing_attempts(session_id,stage,state) VALUES (?,'refinement','processing')",(session,))
    store.close()
    await app.recover_interrupted_jobs()
    store=FrameStore(tmp_path/'receipts.db')
    assert store.db.execute('SELECT state FROM processing_attempts WHERE session_id=?',(session,)).fetchone()[0]=='failed'
    assert store.db.execute('SELECT pcm FROM frames WHERE session_id=?',(session,)).fetchone()[0]==b'\x01\x00'*16
    assert store.db.execute('SELECT state FROM sessions WHERE id=?',(session,)).fetchone()[0]=='recording'
    store.close()


@pytest.mark.asyncio
async def test_intelligence_does_not_commit_after_selected_revision_changes(tmp_path,monkeypatch):
    import receipts.app as app
    monkeypatch.setattr(app,'DATA',tmp_path);monkeypatch.setattr(app,'recording_active',False);monkeypatch.setattr(app,'active_worker',None)
    store=FrameStore(tmp_path/'receipts.db');session=store.start('fixture',True)
    store.add_line(session,{'channel':0,'t_start_ms':0,'t_end_ms':100,'text':'source text'});store.stop(session)
    with store.db:store.db.execute("INSERT INTO transcript_coverage VALUES (?,'finished')",(session,))
    store.close()
    async def fake_extract(lines,*,client,diagnostics):
        changed=FrameStore(tmp_path/'receipts.db')
        changed.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':'revised text'}]);changed.close()
        return [{'kind':'proposal','status':'proposed','text':'candidate','citation':Citation(lines[0].line_id,1,0,6,'source'),'citations':[Citation(lines[0].line_id,1,0,6,'source')]}]
    class Client:
        def __init__(self,**kwargs):pass
        async def post(self,path,json):pass
        async def aclose(self):pass
    monkeypatch.setattr(app,'extract',fake_extract);monkeypatch.setattr(app.httpx,'AsyncClient',Client)
    await app.process_notes(session)
    store=FrameStore(tmp_path/'receipts.db')
    assert store.db.execute('SELECT COUNT(*) FROM canonical_events').fetchone()[0]==0
    state,error=store.db.execute('SELECT state,error FROM notes_jobs WHERE session_id=?',(session,)).fetchone()
    assert state=='stale' and 'changed' in error
    store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('coverage,expected', [('finished','review_required'),('incomplete','blocked')])
async def test_pipeline_uses_complete_live_transcript_if_refinement_fails(tmp_path,monkeypatch,coverage,expected):
    import receipts.app as app
    from receipts.audio import Frame
    from receipts import jobs
    monkeypatch.setattr(app,'DATA',tmp_path);monkeypatch.setattr(app,'ROOT',tmp_path)
    monkeypatch.setattr(app,'recording_active',False);monkeypatch.setattr(app,'active_worker',None)
    store=FrameStore(tmp_path/'receipts.db');session=store.start('synthetic',True)
    store.append(session,Frame(0,0,0,b'\x00\x00'*1600));store.add_line(session,{'channel':0,'t_start_ms':0,'t_end_ms':100,'text':'Example speech.'});store.stop(session)
    with store.db:
        store.db.execute('INSERT INTO transcript_coverage VALUES (?,?)',(session,coverage))
        jobs.queue_pipeline(store.db,session,False)
    store.close();calls=[]
    async def refine(session_id,**kwargs):
        s=FrameStore(tmp_path/'receipts.db')
        with s.db:s.db.execute("INSERT OR REPLACE INTO refinement_jobs VALUES (?,'failed','Refinement unavailable')",(session_id,))
        s.close()
    async def notes(session_id):
        calls.append('notes');s=FrameStore(tmp_path/'receipts.db')
        with s.db:s.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?,'ready','[]',NULL)",(session_id,))
        s.close()
    monkeypatch.setattr(app,'process_refinement',refine);monkeypatch.setattr(app,'process_notes',notes)
    await app.process_after_stop(session,None)
    store=FrameStore(tmp_path/'receipts.db');pipeline=jobs.pipeline(store.db,session)
    assert pipeline['state']==expected
    assert calls==(['notes'] if coverage=='finished' else [])
    assert any(step['stage']=='refinement' and step['state']==('skipped' if coverage=='finished' else 'blocked') for step in pipeline['steps'])
    store.close()


@pytest.mark.asyncio
async def test_refinement_does_not_replace_selected_speaker_labels(tmp_path,monkeypatch):
    import receipts.app as app
    monkeypatch.setattr(app,'DATA',tmp_path);monkeypatch.setattr(app,'ROOT',tmp_path);monkeypatch.setattr(app,'recording_active',False);monkeypatch.setattr(app,'active_worker',None)
    store=FrameStore(tmp_path/'receipts.db');sid=store.start('fixture',True);store.stop(sid)
    version=store.create_version(sid,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':'Hello','speaker':'Confirmed person'}]);store.close()
    model=tmp_path/'models'/'faster-whisper-small';model.mkdir(parents=True)
    for name in ('model.bin','config.json','tokenizer.json'): (model/name).touch()
    class Process:
        returncode=0
        async def communicate(self): return json.dumps([{'channel':0,'start_ms':2000,'end_ms':3000,'text':'Different timing'}]).encode(),b''
    async def mocked(*args,**kwargs): return Process()
    monkeypatch.setattr(app.asyncio,'create_subprocess_exec',mocked)
    await app.process_refinement(sid)
    store=FrameStore(tmp_path/'receipts.db')
    assert store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(sid,)).fetchone()[0]==version
    state,error=store.db.execute('SELECT state,error FROM refinement_jobs WHERE session_id=?',(sid,)).fetchone()
    assert state=='failed' and 'speaker labels' in error.lower()
    store.close()


@pytest.mark.asyncio
async def test_stale_intelligence_completion_does_not_overwrite_newer_revision_state(tmp_path,monkeypatch):
    import receipts.app as app
    monkeypatch.setattr(app,'DATA',tmp_path);monkeypatch.setattr(app,'recording_active',False);monkeypatch.setattr(app,'active_worker',None)
    store=FrameStore(tmp_path/'receipts.db');sid=store.start('fixture',True);store.stop(sid)
    store.create_version(sid,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':'Original words.'}])
    with store.db: store.db.execute("INSERT INTO transcript_coverage VALUES (?, 'finished')",(sid,))
    store.close()
    async def change_during_run(*args,**kwargs):
        other=FrameStore(tmp_path/'receipts.db')
        other.create_version(sid,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':'Corrected words.'}]);other.close()
        return [],{'run_id':'old-result'}
    class Client:
        def __init__(self,**kwargs): pass
        async def post(self,*args,**kwargs): pass
        async def aclose(self): pass
    monkeypatch.setattr(app.intelligence,'run',change_during_run);monkeypatch.setattr(app.httpx,'AsyncClient',Client)
    await app.process_notes(sid)
    store=FrameStore(tmp_path/'receipts.db')
    assert store.db.execute('SELECT state FROM notes_jobs WHERE session_id=?',(sid,)).fetchone()[0]=='stale'
    assert store.db.execute('SELECT COUNT(*) FROM intelligence_runs WHERE id=?',('old-result',)).fetchone()[0]==0
    store.close()


def test_refinement_uses_selected_language_without_model_inference(tmp_path,monkeypatch):
    import sys
    from types import SimpleNamespace
    from receipts import refine_worker
    from receipts.audio import Frame
    store=FrameStore(tmp_path/'test.db');sid=store.start('fixture',True)
    store.append(sid,Frame(0,0,0,b'\0\0'*1600));store.stop(sid)
    with store.db: store.db.execute("INSERT INTO speech_languages(session_id,selected) VALUES (?,?)",(sid,'auto'))
    store.close();model=tmp_path/'model';model.mkdir()
    for name in ('model.bin','config.json','tokenizer.json'): (model/name).touch()
    monkeypatch.setenv('VERDICT_WHISPER_DEVICE','cpu');monkeypatch.setattr(refine_worker,'admit',lambda _:None)
    calls=[]
    class Engine:
        def __init__(self,*args,**kwargs): pass
        def transcribe(self,*args,**kwargs):
            calls.append(kwargs)
            return [SimpleNamespace(start=0,end=.1,text='test')],SimpleNamespace(language='hi',language_probability=.8)
    monkeypatch.setitem(sys.modules,'faster_whisper',SimpleNamespace(WhisperModel=Engine))
    lines=refine_worker.run(tmp_path/'test.db',sid,model)
    assert lines[0]['text']=='test' and calls[0]['language'] is None
    store=FrameStore(tmp_path/'test.db')
    data=json.loads(store.db.execute('SELECT detected_json FROM speech_languages WHERE session_id=?',(sid,)).fetchone()[0])
    assert data['0']['language']=='hi' and data['0']['source']=='refinement'
    store.close()


@pytest.mark.asyncio
async def test_refinement_transfers_unambiguous_labels_to_new_revision(tmp_path,monkeypatch):
    import receipts.app as app
    monkeypatch.setattr(app,'DATA',tmp_path);monkeypatch.setattr(app,'ROOT',tmp_path);monkeypatch.setattr(app,'recording_active',False);monkeypatch.setattr(app,'active_worker',None)
    store=FrameStore(tmp_path/'receipts.db');sid=store.start('fixture',True);store.stop(sid)
    original=store.create_version(sid,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':'Original','speaker':'Reviewed A'}]);store.close()
    model=tmp_path/'models'/'faster-whisper-small';model.mkdir(parents=True)
    for name in ('model.bin','config.json','tokenizer.json'): (model/name).touch()
    class Process:
        returncode=0
        async def communicate(self): return json.dumps([{'channel':0,'start_ms':0,'end_ms':500,'text':'First'},{'channel':0,'start_ms':500,'end_ms':1000,'text':'Second'}]).encode(),b''
    async def mocked(*args,**kwargs): return Process()
    monkeypatch.setattr(app.asyncio,'create_subprocess_exec',mocked)
    await app.process_refinement(sid)
    store=FrameStore(tmp_path/'receipts.db');selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(sid,)).fetchone()[0]
    assert selected!=original
    assert [row[0] for row in store.db.execute('SELECT speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms',(selected,))]==['Reviewed A','Reviewed A']
    assert store.db.execute('SELECT speaker FROM revision_lines WHERE version_id=?',(original,)).fetchone()[0]=='Reviewed A'
    store.close()
