"""Inspect journal PCM and quantify differences from the WAV playback timeline."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from receipts.playback import audio_length, wav_chunks

p=argparse.ArgumentParser(); p.add_argument('database',type=Path); p.add_argument('session'); p.add_argument('--channel',type=int,default=0); args=p.parse_args()
with sqlite3.connect(args.database) as db:
    rows=db.execute('SELECT sequence,capture_ms,pcm FROM frames WHERE session_id=? AND channel=? ORDER BY sequence',(args.session,args.channel)).fetchall()
    total=audio_length(db,args.session,args.channel)
if not rows: raise SystemExit('No frames for this channel')
raw=b''.join(r[2] for r in rows); wav=b''.join(wav_chunks(args.database.resolve(),args.session,args.channel,total))[44:]
a=np.frombuffer(raw,dtype='<i2').astype(np.float64)/32768
expected=0; gaps=overlaps=discontinuous=missing=0
for i,(seq,ms,pcm) in enumerate(rows):
    missing += max(0,seq-(rows[i-1][0]+1 if i else 0))
    start=ms*16; delta=start-expected
    if delta>0: gaps+=delta; discontinuous+=1
    if delta<0: overlaps-=delta; discontinuous+=1
    expected=max(expected,start+len(pcm)//2)
print(json.dumps({'frames':len(rows),'missing_sequences':missing,'raw_samples':len(a),'playback_samples':len(wav)//2,'gap_samples':gaps,'overlap_samples':overlaps,'timestamp_discontinuities':discontinuous,'waveforms_identical':raw==wav,'peak':float(np.max(np.abs(a))),'rms':float(np.sqrt(np.mean(a*a))),'clipped_sample_fraction':float(np.mean(np.abs(a)>=32767/32768)),'note':'Raw PCM is the recognizer input if no queue loss; playback inserts gaps and trims overlaps. Queue loss is not recorded per frame.'},indent=2))
