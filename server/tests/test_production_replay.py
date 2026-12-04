"""Optional integration regression over the retained local production response."""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[2]

def test_retained_production_replay_matches_api_and_benchmark():
    if not (ROOT/'private-evaluation/verdict_3_expected.json').exists():
        pytest.skip('Private retained adjudication fixture not provided')
    db=ROOT/'data/receipts.db'
    if not db.exists(): pytest.skip('Retained production diagnostics are unavailable')
    connection=sqlite3.connect(f'file:{db.as_posix()}?mode=ro',uri=True)
    try:
        found=connection.execute('SELECT 1 FROM intelligence_runs WHERE id=?',('bdadac6494994bf9b0e61034e35bf17e',)).fetchone()
    finally:
        connection.close()
    if not found: pytest.skip('The retained production run is unavailable')
    output=subprocess.check_output([sys.executable,str(ROOT/'bench/replay_production_run.py'),'bdadac6494994bf9b0e61034e35bf17e'],cwd=ROOT,text=True,encoding='utf-8')
    result=json.loads(output)
    assert result['production_persistence_api_benchmark_equal']
    tasks=[g for g in result['entities'] if g['kind']=='commitment']
    assert len(tasks)==2
    api=next(g for g in tasks if g['text']=='Complete the authentication API.')
    assert api['owner']=='Rahul' and api['deadline']=='Monday' and api['original_deadline']=='Friday'
    assert [h['value'] for h in api['deadline_history']]==['Friday','Monday']
    assert api['personal_acceptance']=='unknown'
    assert 'deadline: Monday' in result['summary']

