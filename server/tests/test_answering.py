import json
import sys
from pathlib import Path
import httpx
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.answering import select_excerpts


@pytest.mark.asyncio
async def test_local_history_selection_accepts_only_exact_retrieved_text():
    sources=[{'id':'E1','text':'Reviewed record: Database testing; owner: Rahul','reference':{'session_id':'meeting','source_id':'event'}}]
    async def good(request):
        data=json.loads(request.content)
        assert data['format']['properties'] and 'Database testing' in data['prompt']
        return httpx.Response(200,json={'response':json.dumps({'insufficient':False,'excerpts':[{'source_id':'E1','quote':'owner: Rahul'}]}),'done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',transport=httpx.MockTransport(good)) as client:
        result=await select_excerpts('Who owns database testing?',sources,client,'fixture-model')
    assert result['status']=='evidence_selected' and result['excerpts'][0]['quote']=='owner: Rahul'
    async def bad(request): return httpx.Response(200,json={'response':json.dumps({'insufficient':False,'excerpts':[{'source_id':'E1','quote':'owner: Maya'}]}),'done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',transport=httpx.MockTransport(bad)) as client:
        with pytest.raises(ValueError,match='not retrieved'): await select_excerpts('Who owns it?',sources,client,'fixture-model')


@pytest.mark.asyncio
async def test_local_history_selection_abstains_on_missing_evidence():
    assert (await select_excerpts('Who owns it?',[],None,'unused'))['status']=='insufficient_evidence'
