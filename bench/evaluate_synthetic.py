"""Independent synthetic meeting evaluation; no inference unless --run is specified."""
import argparse
import asyncio
import json
import sys
import time
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'server'))
from receipts import intelligence, reconciliation, ollama_notes
from receipts.evidence import LineRevision, validate_citation, Citation


def validate_suite(suite):
    scenarios=suite['scenarios']; ids=set()
    for case in scenarios:
        if case['id'] in ids or case['split'] not in ('development','heldout') or not case['lines']:
            raise ValueError('Invalid scenario identity, split or lines')
        ids.add(case['id'])
        for event in case['events']:
            if not isinstance(event['source'],int) or not 0<=event['source']<len(case['lines']) or not event['type']:
                raise ValueError('Invalid independently authored reference')
        for entity in case.get('entities',[]):
            if entity.get('kind') not in ('decision','commitment') or not entity.get('event_indices') or any(isinstance(i,bool) or not isinstance(i,int) or not 0<=i<len(case['events']) for i in entity['event_indices']):
                raise ValueError('Invalid independent entity reference')
    if len(scenarios)<12 or {x['split'] for x in scenarios}!={'development','heldout'}: raise ValueError('Expected 12 scenarios with both splits')
    return scenarios


def schema_metrics(diagnostics):
    schemas=[ollama_notes.RoutedEvents,ollama_notes.ReopeningEvents,ollama_notes.FieldRepairs]
    assessed=valid=unassessed=0
    for record in diagnostics or []:
        if 'raw_response' not in record: continue
        model=next((cls for cls in schemas if record.get('schema')==cls.model_json_schema()),None)
        if model is None:
            unassessed+=1;continue
        assessed+=1
        try:
            if record.get('done_reason')=='length': raise ValueError('truncated')
            model.model_validate_json(record['raw_response']);valid+=1
        except (TypeError,ValueError): pass
    return {'valid':valid,'assessed':assessed,'unassessed':unassessed,'valid_rate':valid/assessed if assessed else None}


def score_case(case,claims,diagnostics=None):
    lines=[LineRevision(f'L{i}',1,t,i*1000,(i+1)*1000) for i,t in enumerate(case['lines'])]
    by_id={line.line_id:line for line in lines}; valid=[]
    for claim in claims:
        citations=claim.get('citations') or []
        ok=bool(citations)
        for c in citations:
            try:
                c=Citation(**c) if isinstance(c,dict) else c
                ok=ok and c.line_id in by_id and validate_citation(by_id[c.line_id],c)
            except (TypeError,ValueError,AttributeError): ok=False
        valid.append(bool(ok))
    used=set(); matches=[]
    for ref in case['events']:
        source_id=f"L{ref['source']}"
        choices=[]
        for i,claim in enumerate(claims):
            citations=claim.get('citations') or []
            cites_source=any((x.get('line_id') if isinstance(x,dict) else x.line_id)==source_id for x in citations)
            if i not in used and valid[i] and cites_source and claim.get('event_type',claim.get('kind'))==ref['type']:
                choices.append(i)
        if choices:
            i=choices[0];used.add(i);matches.append((ref,claims[i]))
    checks={}
    for field in ('owner','previous_owner','deadline','previous_deadline'):
        applicable=[(ref,c) for ref,c in matches if field in ref]
        correct=sum(str(c.get(field) or '').casefold()==str(ref[field]).casefold() for ref,c in applicable)
        total=sum(field in ref for ref in case['events'])
        checks[field]={'correct':correct,'matched_with_reference':len(applicable),'reference_total':total, 'accuracy_among_matched':correct/len(applicable) if applicable else None, 'coverage_accuracy':correct/total if total else None}
    entities=reconciliation.propose([{**c,'id':str(i)} for i,c in enumerate(claims)],'synthetic')
    identities=[(x['kind'],(x.get('normalized_task_identity') or x.get('text') or '').casefold()) for x in entities if x['kind']=='commitment']
    # Optional independent entity references identify expected event indices;
    # absent annotations remain unavailable rather than fabricated scores.
    reference_entities=case.get('entities')
    entity_metrics=None
    if reference_entities is not None:
        pairs={next(i for i,r in enumerate(case['events']) if r is ref):next(i for i,c in enumerate(claims) if c is claim) for ref,claim in matches}
        used_groups=set(); entity_matches=[]
        for reference in reference_entities:
            expected={pairs[i] for i in reference['event_indices'] if i in pairs}
            options=[]
            for i,group in enumerate(entities):
                actual={int(e['id']) for e in group['events']}
                if i not in used_groups and group['kind']==reference['kind'] and expected & actual:
                    options.append((len(expected & actual),-len(actual-expected),-i,i))
            if options:
                chosen=max(options)[-1];used_groups.add(chosen);entity_matches.append((reference,entities[chosen]))
        fields={}
        for field in ('owner','original_owner','deadline','original_deadline'):
            total=sum(field in ref for ref in reference_entities)
            matched=[(ref,group) for ref,group in entity_matches if field in ref]
            correct=sum(str(group.get(field) or '').casefold()==str(ref[field] or '').casefold() for ref,group in matched)
            fields[field]={'correct':correct,'matched_with_reference':len(matched),'reference_total':total,
                           'accuracy_among_matched':correct/len(matched) if matched else None,'coverage_accuracy':correct/total if total else None}
        entity_metrics={'reference_total':len(reference_entities),'matched':len(entity_matches),'predicted_total':len(entities),
                        'unmatched_references':len(reference_entities)-len(entity_matches),'unmatched_predictions':len(entities)-len(entity_matches),
                        'fields':fields,'method':'one-to-one event-membership overlap heuristic; human adjudication required'}
    field_evidence={}
    for field in ('owner','previous_owner','deadline'):
        applicable=[(i,c) for i,c in enumerate(claims) if c.get(field)]
        supported=sum(bool(valid[i] and any(str(c[field]).casefold() in (x.get('quote','') if isinstance(x,dict) else x.quote).casefold() for x in c.get('citations',[]))) for i,c in applicable)
        field_evidence[field]={'literal_supported':supported,'values_present':len(applicable),'note':'Literal provenance only; does not establish semantic entailment.'}
    tp=len(matches); fp=len(claims)-tp; fn=len(case['events'])-tp
    return {'reference_events':len(case['events']),'candidate_events':len(claims),'matched_correct_type':tp,'false_positives':fp,'false_negatives':fn,
            'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/(tp+fn) if tp+fn else None,
            'valid_evidence':sum(valid),'invalid_evidence':len(valid)-sum(valid),'field_checks':checks,
            'duplicate_suggested_commitment_keys':len(identities)-len(set(identities)),
            'unsupported_personal_acceptance':sum(x.get('personal_acceptance') not in (None,'unknown') for x in entities),
            'entity_matching_accuracy':(entity_metrics['matched']/entity_metrics['reference_total'] if entity_metrics and entity_metrics['reference_total'] else None),
            'historical_deadline_accuracy':entity_metrics['fields']['original_deadline'] if entity_metrics else None,'entity_metrics':entity_metrics,'field_evidence':field_evidence,'schema_reliability':schema_metrics(diagnostics),
            'matching_details':{'pairs':[{'reference_index':case['events'].index(ref),'candidate_index':next(i for i, c in enumerate(claims) if c is claim)} for ref,claim in matches], 'unmatched_candidate_indices':[i for i in range(len(claims)) if i not in used], 'unmatched_reference_indices':[i for i,ref in enumerate(case['events']) if not any(ref is pair[0] for pair in matches)]},
            'note':'Source/type matching is heuristic; semantic adjudication is required. Unmatched fields count in reference_total.'}


async def run(scenarios, include_diagnostics=False):
    import httpx
    import psutil
    from receipts.ollama_notes import MODEL
    def resource_snapshot():
        snapshot={'available_ram_bytes':psutil.virtual_memory().available,'gpu_memory':None}
        try:
            snapshot['gpu_memory']=subprocess.run(['nvidia-smi','--query-gpu=memory.used,memory.free','--format=csv,noheader,nounits'],capture_output=True,text=True,check=True,timeout=5).stdout.strip()
        except (OSError,subprocess.SubprocessError): pass
        return snapshot
    results=[]
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',timeout=120,trust_env=False) as client:
        for case in scenarios:
            lines=[LineRevision(f'L{i}',1,t,i*1000,(i+1)*1000) for i,t in enumerate(case['lines'])]
            diagnostics=[]
            try:
                before=resource_snapshot(); started=time.monotonic()
                claims,meta=await intelligence.run(lines,'synthetic',client=client,diagnostics=diagnostics)
                results.append({'id':case['id'],'metrics':score_case(case,claims,diagnostics),'metadata':meta,
                                'elapsed_seconds':time.monotonic()-started,'resources_before':before,'resources_after':resource_snapshot(),
                                'model_load_duration_seconds':next((d['load_duration_ns']/1e9 for d in diagnostics if d.get('load_duration_ns') is not None),None),
                                'model_pass_durations':[{'pass':d.get('pass'),'seconds':d.get('duration_seconds')} for d in diagnostics if d.get('raw_response') is not None],
                                **({'private_diagnostics': {'lines':case['lines'],'claims':claims,'records':diagnostics, 'entities':reconciliation.propose([{**c,'id':str(i)} for i,c in enumerate(claims)],'synthetic')}} if include_diagnostics else {})})
            except Exception as exc:
                results.append({'id':case['id'],'status':'blocked_or_failed','error':str(exc),'resources_at_failure':resource_snapshot()})
                break  # Avoid repeatedly attempting an admission failure.
        try: await client.post('/api/generate',json={'model':MODEL,'keep_alive':0})
        except httpx.HTTPError: pass
    return {'mode':'fresh_inference','model':MODEL,'results':results,'human_adjudicated':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', type=Path, default=ROOT/'server/tests/fixtures/synthetic_meetings.json')
    parser.add_argument('--split',choices=['development','heldout'],default='heldout')
    parser.add_argument('--private-diagnostics',action='store_true',help='Include sensitive source and model data; output must be inside ignored data directory')
    parser.add_argument('--run',action='store_true',help='Run local model under existing admission safeguards')
    parser.add_argument('--output',type=Path,default=ROOT/'data'/'synthetic_evaluation.json')
    args=parser.parse_args()
    cases=validate_suite(json.loads(args.suite.read_text(encoding='utf-8-sig')))
    selected=[x for x in cases if x['split']==args.split]
    if not args.run:
        print(json.dumps({'mode':'fixture_validation_only','total':len(cases),'selected':len(selected),'split':args.split}));return
    if args.private_diagnostics and not args.output.resolve().is_relative_to((ROOT/'data').resolve()): raise ValueError('Private diagnostics must remain in ignored data directory')
    report=asyncio.run(run(selected, args.private_diagnostics));args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'mode':report['mode'],'model':report['model'],'cases_attempted':len(report['results']),'output':str(args.output),'human_adjudicated':False}))
    if any(x.get('status')=='blocked_or_failed' for x in report['results']): raise SystemExit(2)


if __name__=='__main__': main()
