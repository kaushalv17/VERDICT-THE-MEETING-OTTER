"""Shared extraction and source-ordering path for production and benchmarks."""
import hashlib
import json
import time
import uuid
from dataclasses import asdict, is_dataclass
from . import ollama_notes

PIPELINE_VERSION = 'intelligence-2'

def fingerprint(lines):
    return hashlib.sha256(json.dumps([asdict(x) for x in lines],sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def _plain(value):
    return asdict(value) if is_dataclass(value) else value

async def run(lines, version, *, client, diagnostics, mode='fresh_inference', extractor=None, window_builder=None):
    if mode not in ('fresh_inference','recorded_response_replay','synthetic_fixture','mocked_test'):
        raise ValueError('Unknown execution mode')
    started=time.monotonic()
    input_fingerprint=fingerprint(lines)
    claims=[]; seen=set()
    selected_extractor=extractor or (ollama_notes.extract if mode=='recorded_response_replay' else ollama_notes.extract_v2)
    for window in (window_builder or ollama_notes.assemble_windows)(lines):
        for claim in await selected_extractor(window,client=client,diagnostics=diagnostics):
            claim['citation']=_plain(claim['citation'])
            claim['citations']=[_plain(c) for c in claim['citations']]
            key=(claim['kind'],claim['text'].casefold().strip(),tuple((c['line_id'],c['start_char'],c['end_char']) for c in claim['citations']))
            if key not in seen: claims.append(claim); seen.add(key)
    claims=ollama_notes.reconcile(claims,diagnostics)
    if not claims:
        diagnostics.append({'stage':'extraction_outcome', 'outcome':'no_citation_valid_candidates',
                            'reason':'No citation-valid candidates remained. Inspect model responses and validation diagnostics; this does not establish that the meeting lacked actionable content.'})
    order={line.line_id:i for i,line in enumerate(lines)}
    claims.sort(key=lambda c:min(((order.get(x['line_id'],len(lines)),x['start_char']) for x in c['citations']),default=(len(lines),0)))
    calls=[d for d in diagnostics if d.get('raw_response') is not None]
    def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    for record in calls:
        record['request_fingerprint'] = digest({'model':record.get('model'), 'prompt':record.get('prompt'), 'schema':record.get('schema'), 'options':record.get('options')})
        record['extraction_contract'] = 'reopening-2+coverage-2' if selected_extractor is ollama_notes.extract_v2 else 'legacy-or-custom'
    metadata={'run_id':uuid.uuid4().hex,'version_id':version,'input_fingerprint':input_fingerprint,
              'pipeline_version':PIPELINE_VERSION,'extraction_contract': 'reopening-2+coverage-2' if selected_extractor is ollama_notes.extract_v2 else 'legacy-or-custom', 'execution_mode':mode,'model':calls[0].get('model') if calls else None,
              'generation_options':[d.get('options') for d in calls],
              'prompt_fingerprints':[digest(d.get('prompt')) for d in calls],
              'schema_fingerprints':[digest(d.get('schema')) for d in calls],
              'duration_seconds':time.monotonic()-started}
    return claims,metadata
