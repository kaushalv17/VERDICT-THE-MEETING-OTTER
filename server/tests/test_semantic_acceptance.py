import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('semantic_acceptance', ROOT / 'bench' / 'semantic_acceptance.py')
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def test_atomic_report_preserves_completed_fixture(tmp_path):
    path = tmp_path / 'result.json'
    report = {'fixtures': {'first': {'status': 'failed', 'metrics': {'true_positives': 6}}, 'second': {'status': 'incomplete'}}}
    bench.persist(path, report)
    report['fixtures']['second'] = {'status': 'blocked', 'error': 'memory'}
    bench.persist(path, report)
    stored = json.loads(path.read_text(encoding='utf-8'))
    assert stored['fixtures']['first']['metrics']['true_positives'] == 6
    assert stored['fixtures']['second']['status'] == 'blocked'
    assert not list(tmp_path.glob('*.tmp'))


def test_matching_does_not_credit_two_candidates_to_one_reference():
    c = {'kind':'action', 'status':'pending', 'text':'frontend deployment pending', 'owner':None, 'deadline':None, 'event':{}, 'citations':[1], 'citation_valid':True}
    result = bench.evaluate([c, c.copy()])
    assert result['true_positives'] == 1
    assert result['false_positives'] == 1
    assert result['candidate_precision'] == .5
    assert result['historical_metrics']['semantic_precision'] == 1


def test_verdict3_scorer_separates_type_errors_and_duplicate_entities():
    from verdict3_score import score
    expected={'events':[{'id':'one','kind':'decision','source':'We decided to use option A.'}],
              'decisions':[{'text':'Use option A'}], 'commitments':[]}
    claims=[{'kind':'action','event_type':'assignment','citation_valid':True,'citations':[{'quote':'We decided to use option A.'}]}]
    groups=[{'kind':'commitment','text':'Use option A'},{'kind':'commitment','text':'Use option A'}]
    result=score(claims,groups,expected)
    assert result['event_level']['precision']==0 and result['event_level']['missing_consequential']==1
    assert result['entity_level']['duplicate_entities']==1 and result['entity_level']['actual_decisions']==0
    assert not result['passed']
