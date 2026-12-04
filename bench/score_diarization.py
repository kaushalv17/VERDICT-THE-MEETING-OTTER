"""Score anonymous diarization turns against independently annotated intervals.

Usage: python bench/score_diarization.py annotations.json turns.json
Each file is a JSON array of {channel,start_ms,end_ms,speaker}. Speaker IDs are
arbitrary strings. Scores exclude reference overlap and use 10 ms bins; this is
not standard collar-adjusted DER. Never use model output as the reference.
"""
import json
import sys
from pathlib import Path


def score(reference, hypothesis, step_ms=10):
    if not reference or step_ms <= 0:
        raise ValueError('A nonempty independently annotated reference is required.')
    for item in reference + hypothesis:
        if item['channel'] not in (0,1) or not isinstance(item['start_ms'],int) or not isinstance(item['end_ms'],int) or item['start_ms'] < 0 or item['end_ms'] <= item['start_ms']:
            raise ValueError('Invalid interval.')
    result = {}
    for channel in sorted({x['channel'] for x in reference + hypothesis}):
        ref = [x for x in reference if x['channel']==channel]
        hyp = [x for x in hypothesis if x['channel']==channel]
        ref_ids = sorted({str(x['speaker']) for x in ref})
        hyp_ids = sorted({str(x['speaker']) for x in hyp})
        if len(ref_ids)>8 or len(hyp_ids)>8: raise ValueError('At most eight speakers per channel are supported.')
        end = max((x['end_ms'] for x in ref+hyp),default=0)
        pairs=[]; overlap=0
        for start in range(0,end,step_ms):
            point=start+step_ms/2
            active_ref={str(x['speaker']) for x in ref if x['start_ms']<=point<x['end_ms']}
            active_hyp={str(x['speaker']) for x in hyp if x['start_ms']<=point<x['end_ms']}
            if len(active_ref)>1:
                overlap+=1
                continue
            pairs.append((active_ref,active_hyp))
        # Maximize correct reference speech under a one-to-one cluster mapping.
        n=max(len(ref_ids),len(hyp_ids))
        padded_ref=ref_ids+[None]*(n-len(ref_ids))
        padded_hyp=hyp_ids+[None]*(n-len(hyp_ids))
        best={}
        if n:
            weights={(h,r):sum(1 for a,b in pairs if r in a and h in b) for h in hyp_ids for r in ref_ids}
            states={0:(0,[])}
            for h in padded_hyp:
                updated={}
                for mask,(value,assigned) in states.items():
                    for j,r in enumerate(padded_ref):
                        if mask & (1<<j): continue
                        key=mask | (1<<j); candidate=value+weights.get((h,r),0)
                        if key not in updated or candidate>updated[key][0]: updated[key]=(candidate,assigned+[r])
                states=updated
            perm=states[(1<<n)-1][1]
            best={h:r for h,r in zip(padded_hyp,perm) if h is not None and r is not None}
        missed=false_alarm=confusion=0
        for a,b in pairs:
            if a and not b: missed+=1
            elif not a and b: false_alarm+=1
            elif a and b and not any(best.get(h) in a for h in b): confusion+=1
        speech=sum(bool(a) for a,_ in pairs)
        result[str(channel)]={'reference_speech_ms':speech*step_ms,'excluded_reference_overlap_ms':overlap*step_ms,
          'missed_ms':missed*step_ms,'false_alarm_ms':false_alarm*step_ms,'confusion_ms':confusion*step_ms,
          'error_rate':(missed+false_alarm+confusion)/speech if speech else None,
          'mapping':best,'bin_ms':step_ms}
    return result


if __name__=='__main__':
    if len(sys.argv)!=3: raise SystemExit(__doc__)
    print(json.dumps({'method':'10 ms bins; reference overlap excluded; optimal per-channel mapping; no collar; extra hypothesis speakers during reference speech are not separately penalized','channels':score(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')),json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig')))},indent=2))
