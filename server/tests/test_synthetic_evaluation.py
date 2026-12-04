import json
import sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'bench'))
from evaluate_synthetic import validate_suite, score_case


def test_suite_has_independent_development_and_heldout_meetings():
    cases=validate_suite(json.loads((ROOT/'server/tests/fixtures/synthetic_meetings.json').read_text(encoding='utf-8-sig')))
    assert len(cases)>=12 and len({c['domain'] for c in cases})>=5
    assert len([c for c in cases if c['split']=='heldout'])>=6


def test_scorer_penalizes_wrong_type_duplicates_and_invalid_offsets():
    case={'lines':['Jo will test the antenna.'],'events':[{'source':0,'type':'assignment','owner':'Jo'}]}
    citation={'line_id':'L0','revision':1,'start_char':0,'end_char':25,'quote':'Jo will test the antenna.'}
    good={'kind':'action','event_type':'assignment','text':'Test the antenna','owner':'Jo','citations':[citation]}
    result=score_case(case,[good,good])
    assert result['matched_correct_type']==1 and result['false_positives']==1 and result['valid_evidence']==2
    bad={**good,'event_type':'decision','citations':[{**citation,'quote':'forged'}]}
    result=score_case(case,[bad])
    assert result['matched_correct_type']==0 and result['invalid_evidence']==1 and result['false_negatives']==1


def test_entity_and_historical_field_metrics_use_optional_independent_references():
    text='Jo will test the antenna by Friday.'
    case={'lines':[text], 'events':[{'source':0,'type':'assignment','owner':'Jo','deadline':'Friday'}],
          'entities':[{'kind':'commitment','event_indices':[0],'owner':'Jo','deadline':'Friday','original_deadline':'Friday'},
                      {'kind':'commitment','event_indices':[0],'owner':'Mina'}]}
    citation={'line_id':'L0','revision':1,'start_char':0,'end_char':len(text),'quote':text}
    claim={'kind':'action','event_type':'assignment','text':'Test the antenna','task_reference':'test antenna','owner':'Jo','deadline':'Friday','citations':[citation]}
    result=score_case(case,[claim])
    assert result['entity_metrics']['matched']==1 and result['entity_metrics']['reference_total']==2
    assert result['entity_metrics']['fields']['owner']['accuracy_among_matched']==1
    assert result['entity_metrics']['fields']['owner']['coverage_accuracy']==.5
    assert result['historical_deadline_accuracy']['coverage_accuracy']==1
    assert result['field_evidence']['deadline']['literal_supported']==1
    assert result['schema_reliability']['valid_rate'] is None


def test_schema_reliability_distinguishes_invalid_and_unassessed_calls():
    from evaluate_synthetic import schema_metrics
    from receipts.ollama_notes import RoutedEvents
    schema=RoutedEvents.model_json_schema()
    records=[{'schema':schema,'raw_response':'{"events": []}','done_reason':'stop'},
             {'schema':schema,'raw_response':'{"events": 42}','done_reason':'stop'},
             {'schema':{'unknown':True},'raw_response':'{}'}]
    assert schema_metrics(records)=={'valid':1,'assessed':2,'unassessed':1,'valid_rate':.5}
