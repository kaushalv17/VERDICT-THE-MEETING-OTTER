"""Replay recorded genuine Ollama responses; performs no inference or network access."""
import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'server'), str(ROOT / 'bench')]
from receipts.evidence import LineRevision
from receipts import ollama_notes, intelligence
from receipts.reconciliation import propose
from verdict3_score import score

async def main():
    saved = json.loads((ROOT/'data/semantic_verdict3_qwen17.json').read_text(encoding='utf-8'))
    entry = saved['fixtures']['verdict_3_actual.json']
    responses = [d for d in entry['diagnostics'] if d.get('raw_response') and d.get('pass') in ('canonical_routing','typed_field_repair','focused_empty_retry')]
    fixture = json.loads((ROOT/'server/tests/fixtures/verdict_3_actual.json').read_text(encoding='utf-8'))
    lines = [LineRevision(f'L{i}',1,t,i*1000,(i+1)*1000) for i,t in enumerate(fixture['lines'])]
    remaining = iter(responses)
    async def handler(request):
        record = next(remaining)
        body = json.loads(request.content)
        if body['format'] != record['schema'] or body['prompt'] != record['prompt']:
            raise RuntimeError('Saved response does not match this request; replay stopped')
        return httpx.Response(200,json={'response':record['raw_response'],'done_reason':record.get('done_reason','stop')})
    # Admission is bypassed solely because MockTransport cannot start inference.
    with patch.object(ollama_notes,'notes_admission',lambda: None):
        async with httpx.AsyncClient(base_url='http://replay.invalid',transport=httpx.MockTransport(handler)) as client:
            claims, metadata = await intelligence.run(lines,'fixture',client=client,diagnostics=[],mode='recorded_response_replay')
    for i,c in enumerate(claims): c['id']=f'fixture-{i}'
    expected=json.loads((ROOT/'server/tests/fixtures/verdict_3_expected.json').read_text(encoding='utf-8'))
    result=score(claims,propose(claims,'fixture'),expected,lines)
    print(json.dumps({'mode':'replay of recorded genuine inference; no new inference','source_run_id':saved['run_id'],'pipeline_metadata':metadata,'metrics':result},indent=2))

if __name__ == '__main__': asyncio.run(main())
