"""Offline local speaker clustering. Channels are clustered independently."""
import json
import sqlite3
import sys
from pathlib import Path

MAX_SAMPLES=16000*60*10
SEGMENTATION='model.int8.onnx'
EMBEDDING='3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx'


def annotate(lines, turns):
    """Assign only a single dominant cluster; overlap and insufficient speech stay unknown."""
    result=[]
    for line in lines:
        out=dict(line)
        if out.get('speaker'):
            result.append(out); continue
        start,end=out['start_ms'],out['end_ms']; duration=end-start
        if duration<=0:
            out['speaker']=None; result.append(out); continue
        overlaps={}
        for turn in turns:
            if turn['channel']!=out['channel'] or turn['speaker']<0: continue
            length=max(0,min(end,turn['end_ms'])-max(start,turn['start_ms']))
            if length: overlaps[turn['speaker']]=overlaps.get(turn['speaker'],0)+length
        ranked=sorted(overlaps.items(),key=lambda x:x[1],reverse=True)
        if ranked and ranked[0][1]>=duration*0.75 and (len(ranked)==1 or ranked[1][1]<duration*0.1):
            source='microphone' if out['channel']==0 else 'shared tab'
            out['speaker']=f"Speaker {ranked[0][0]+1} ({source}, anonymous)"
        else: out['speaker']=None
        result.append(out)
    return result


def run(db_path, session, model_dir):
    model_dir=Path(model_dir)
    segmentation=model_dir/SEGMENTATION; embedding=model_dir/EMBEDDING
    if not segmentation.is_file() or not embedding.is_file(): raise RuntimeError('Speaker models are not installed; see docs/DIARIZATION.md.')
    from .refine_worker import admit
    try:
        admit('cpu')
    except RuntimeError as exc:
        raise RuntimeError(str(exc).replace('Refinement admission denied', 'Speaker analysis admission denied')) from exc
    import numpy as np
    import sherpa_onnx as s
    config=s.OfflineSpeakerDiarizationConfig(
        segmentation=s.OfflineSpeakerSegmentationModelConfig(pyannote=s.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(segmentation),window_shift_ratio=0.1)),
        embedding=s.SpeakerEmbeddingExtractorConfig(model=str(embedding)),
        clustering=s.FastClusteringConfig(num_clusters=-1,threshold=0.5), min_duration_on=0.3,min_duration_off=0.5)
    if not config.validate(): raise RuntimeError('Speaker diarization model configuration is invalid.')
    engine=s.OfflineSpeakerDiarization(config)
    if engine.sample_rate!=16000: raise RuntimeError('Speaker model requires an unsupported sample rate.')
    turns=[]
    with sqlite3.connect(Path(db_path).resolve().as_uri()+'?mode=ro',uri=True) as db:
        channels=db.execute('SELECT channel,MAX(capture_ms*16+length(pcm)/2) FROM frames WHERE session_id=? GROUP BY channel',(session,)).fetchall()
        if not channels: raise RuntimeError('No recorded audio is available.')
        for channel,samples in channels:
            if samples>MAX_SAMPLES: raise RuntimeError('Speaker diarization is limited to ten minutes per channel; audio is unchanged.')
            audio=np.zeros(int(samples),dtype=np.float32)
            for timestamp,pcm in db.execute('SELECT capture_ms,pcm FROM frames WHERE session_id=? AND channel=? ORDER BY sequence',(session,channel)):
                values=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768.0
                offset=timestamp*16; audio[offset:offset+len(values)]=values
            for segment in engine.process(audio).sort_by_start_time():
                turns.append({'channel':channel,'start_ms':round(segment.start*1000),'end_ms':round(segment.end*1000),'speaker':segment.speaker})
    return turns


if __name__=='__main__':
    try: print(json.dumps(run(sys.argv[1],sys.argv[2],sys.argv[3])))
    except Exception as exc:
        print(str(exc)[:400],file=sys.stderr); sys.exit(1)
