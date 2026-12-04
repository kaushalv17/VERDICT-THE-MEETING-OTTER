import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'bench'))
from score_diarization import score


def test_speaker_scoring_uses_permutation_and_excludes_overlap():
    ref=[{'channel':0,'start_ms':0,'end_ms':1000,'speaker':'A'},{'channel':0,'start_ms':1000,'end_ms':2000,'speaker':'B'},{'channel':0,'start_ms':1500,'end_ms':1700,'speaker':'A'}]
    hyp=[{'channel':0,'start_ms':0,'end_ms':1000,'speaker':'8'},{'channel':0,'start_ms':1000,'end_ms':1900,'speaker':'3'}]
    r=score(ref,hyp)['0']
    assert r['reference_speech_ms']==1800 and r['excluded_reference_overlap_ms']==200
    assert r['missed_ms']==100 and r['confusion_ms']==0 and r['mapping']=={'3':'B','8':'A'}
    with pytest.raises(ValueError): score([],hyp)
