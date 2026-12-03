import json
import subprocess
import sys
from pathlib import Path


def test_saved_audio_scorer_reports_alignment_without_assuming_boundary_errors(tmp_path):
    (tmp_path/'reference.txt').write_text('Rahul builds the API',encoding='utf-8')
    (tmp_path/'hypothesis.txt').write_text('Rahul builds builds API',encoding='utf-8')
    (tmp_path/'manifest.json').write_text(json.dumps({'samples':[{'id':'fixture','reference':'reference.txt','hypothesis':'hypothesis.txt','terms':{'names':['Rahul']}}]}),encoding='utf-8')
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([sys.executable,str(root/'bench'/'score_meetings.py'),str(tmp_path/'manifest.json')],capture_output=True,text=True,check=True)
    row=json.loads(result.stdout)['results'][0]
    assert row['word_errors']==1 and row['adjacent_repeated_words']==1
    assert row['term_matches']['names']=={'matched':1,'total':1}
    assert row['boundary_errors'] is None and row['silence_hallucinations'] is None
