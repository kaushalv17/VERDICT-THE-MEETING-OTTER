import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import json
import pytest
from receipts import intelligence, reconciliation
from receipts.evidence import LineRevision, Citation

@pytest.mark.asyncio
async def test_shared_pipeline_has_same_operational_state_and_records_mode():
    lines=[LineRevision('l',1,'Mira will prepare the release notes.',0,100)]
    async def fake(lines,*,client,diagnostics):
        cite=Citation('l',1,0,len(lines[0].text),lines[0].text)
        return [{'kind':'action','event_type':'assignment','text':'Prepare release notes','task_reference':'release_notes','owner':'Mira','deadline':None,'citation':cite,'citations':[cite]}]
    a,meta_a=await intelligence.run(lines,'v',client=None,diagnostics=[],mode='mocked_test',extractor=fake)
    b,meta_b=await intelligence.run(lines,'v',client=None,diagnostics=[],mode='recorded_response_replay',extractor=fake)
    assert a==b and meta_a['input_fingerprint']==meta_b['input_fingerprint']
    assert meta_a['execution_mode']=='mocked_test' and meta_b['execution_mode']=='recorded_response_replay'
    for claims in (a,b): claims[0]['id']='same'
    assert reconciliation.propose(a,'v')==reconciliation.propose(b,'v')
