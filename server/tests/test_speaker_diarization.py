import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.speaker_diarization import annotate


def test_diarization_admission_names_the_denied_stage(tmp_path, monkeypatch):
    import pytest
    from receipts import speaker_diarization, refine_worker
    for filename in (speaker_diarization.SEGMENTATION, speaker_diarization.EMBEDDING):
        (tmp_path/filename).touch()
    def deny(_):
        raise RuntimeError('Refinement admission denied: insufficient RAM. Audio remains saved; retry later.')
    monkeypatch.setattr(refine_worker, 'admit', deny)
    with pytest.raises(RuntimeError, match='Speaker analysis admission denied'):
        speaker_diarization.run('unused', 'unused', tmp_path)


def test_anonymous_speakers_uncertain_overlap_and_separate_channels():
    lines=[{'channel':0,'start_ms':0,'end_ms':1000,'text':'a'}, {'channel':0,'start_ms':1000,'end_ms':2000,'text':'b'}, {'channel':1,'start_ms':0,'end_ms':1000,'text':'c'}, {'channel':0,'start_ms':2000,'end_ms':3000,'text':'d','speaker':'Manually corrected'}]
    turns=[{'channel':0,'start_ms':0,'end_ms':1000,'speaker':0},{'channel':0,'start_ms':1000,'end_ms':2000,'speaker':1},{'channel':0,'start_ms':1400,'end_ms':1800,'speaker':0},{'channel':1,'start_ms':0,'end_ms':1000,'speaker':0},{'channel':0,'start_ms':2000,'end_ms':3000,'speaker':0}]
    result=annotate(lines,turns)
    assert result[0]['speaker']=='Speaker 1 (microphone, anonymous)'
    assert result[1]['speaker'] is None
    assert result[2]['speaker']=='Speaker 1 (shared tab, anonymous)'
    assert result[3]['speaker']=='Manually corrected'


def test_repeated_overlapping_turns_do_not_double_count_speaker_coverage():
    line={'channel':0,'start_ms':0,'end_ms':1000,'text':'speech'}
    turns=[{'channel':0,'start_ms':0,'end_ms':400,'speaker':0},
           {'channel':0,'start_ms':0,'end_ms':400,'speaker':0}]
    assert annotate([line],turns)[0]['speaker'] is None


def test_provider_processes_each_recorded_channel_with_mocked_inference(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from receipts import speaker_diarization,refine_worker
    from receipts.store import FrameStore
    from receipts.audio import Frame
    db=tmp_path/'test.db'; store=FrameStore(db); session=store.start('fixture',True)
    store.append(session,Frame(0,0,0,b'\x01\x00'*1600)); store.append(session,Frame(1,0,0,b'\x02\x00'*1600)); store.stop(session); store.close()
    for filename in (speaker_diarization.SEGMENTATION,speaker_diarization.EMBEDDING): (tmp_path/filename).write_bytes(b'mock')
    monkeypatch.setattr(refine_worker,'admit',lambda backend:None)
    calls=[]
    class Config:
        def __init__(self,**kwargs): pass
        def validate(self): return True
    class Result:
        def sort_by_start_time(self): return [SimpleNamespace(start=0.0,end=0.1,speaker=0)]
    class Engine:
        sample_rate=16000
        def __init__(self,config): pass
        def process(self,samples): calls.append(len(samples)); return Result()
    mock=SimpleNamespace(OfflineSpeakerDiarizationConfig=Config,OfflineSpeakerSegmentationModelConfig=Config,OfflineSpeakerSegmentationPyannoteModelConfig=Config,SpeakerEmbeddingExtractorConfig=Config,FastClusteringConfig=Config,OfflineSpeakerDiarization=Engine)
    monkeypatch.setitem(sys.modules,'sherpa_onnx',mock)
    turns=speaker_diarization.run(db,session,tmp_path)
    assert calls==[1600,1600]
    assert [t['channel'] for t in turns]==[0,1]


def test_label_transfer_split_merge_and_ambiguous_alignment():
    from receipts.speaker_diarization import transfer_labels
    old=[{'channel':0,'start_ms':0,'end_ms':1000,'speaker':'A'}, {'channel':0,'start_ms':1000,'end_ms':2000,'speaker':'B'}]
    split=[{'channel':0,'start_ms':0,'end_ms':500,'text':'one'},{'channel':0,'start_ms':500,'end_ms':1000,'text':'two'},{'channel':0,'start_ms':1000,'end_ms':2000,'text':'three'}]
    result,issues=transfer_labels(old,split)
    assert not issues and [x['speaker'] for x in result]==['A','A','B']
    merged,issues=transfer_labels(old,[{'channel':0,'start_ms':0,'end_ms':2000,'text':'mixed'}])
    assert issues and not merged[0].get('speaker')
    shifted,issues=transfer_labels(old,[{'channel':1,'start_ms':0,'end_ms':1000,'text':'other channel'}])
    assert issues and not shifted[0].get('speaker')
    overlapping,issues=transfer_labels([{'channel':0,'start_ms':0,'end_ms':1000,'speaker':'A'},{'channel':0,'start_ms':500,'end_ms':1000,'speaker':'B'}],[{'channel':0,'start_ms':0,'end_ms':1000,'text':'overlap'}])
    assert issues and not overlapping[0].get('speaker')
