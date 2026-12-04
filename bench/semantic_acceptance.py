"""Run real Ollama fixture acceptance. Output and diagnostics contain meeting text."""
import asyncio
import argparse
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
import psutil
import json
import re
import sys
from pathlib import Path
from dataclasses import asdict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
sys.path.insert(0, str(ROOT / 'bench'))
from receipts.evidence import LineRevision
from receipts.ollama_notes import MODEL, assemble_windows, extract, reconcile
from receipts.reconciliation import propose
from receipts import intelligence
from verdict3_score import score as score_verdict3
import httpx


def legacy_evaluate(claims):
    # Fixture-specific manual reference, deliberately separate from production extraction.
    def contains(c, *words):
        text = c['text'].casefold()
        return all(word in text for word in words)
    specs = [
        ('postgres_decision', lambda c: c['kind']=='decision' and c['status']=='accepted' and ('postgres' in c['text'].casefold())),
        ('authentication_assignment', lambda c: c['kind']=='action' and contains(c,'auth','api') and (c.get('owner') or '').casefold()=='rahul'),
        ('database_transfer', lambda c: c['kind']=='ownership_change' and contains(c,'database','test') and (c['event'].get('new_owner') or '').casefold()=='aman'),
        ('kubernetes_proposal', lambda c: c['kind']=='proposal' and contains(c,'kubernetes')),
        ('frontend_pending', lambda c: c['kind'] in ('action','open_item') and 'front' in c['text'].casefold() and ('deploy' in c['text'].casefold())),
        ('next_review', lambda c: c['kind']=='next_step' and contains(c,'auth','database')),
    ]
    matched = {name:[i for i,c in enumerate(claims) if predicate(c)] for name,predicate in specs}
    used = {i for indices in matched.values() for i in indices}
    field_checks = {
        'friday_deadline': any((claims[i].get('deadline') or '').casefold()=='friday' for i in matched['authentication_assignment']),
        'transfer_previous_owner_preserved_or_unknown': any((claims[i]['event'].get('previous_owner') or '').casefold() in ('','divyansh','debianage') for i in matched['database_transfer']),
        'frontend_owner_and_deadline_unknown': any(not claims[i].get('owner') and not claims[i].get('deadline') and claims[i]['status'] != 'assigned' for i in matched['frontend_pending']),
    }
    forbidden = [i for i,c in enumerate(claims) if (c['kind']=='action' and (re.search(r'good morning|discussing.*progress', c['text'],re.I) or len(c['text'].split())<3)) or (c['kind']=='proposal' and len(c['text'].split())>45)]
    keys = [(c['kind'],re.sub(r'\W+',' ',c['text'].casefold()).strip()) for c in claims]
    duplicates = len(keys)-len(set(keys))
    found = sum(bool(x) for x in matched.values())
    return {'reference_events':len(specs), 'matched_events':found, 'semantic_recall':found/len(specs), 'semantic_precision':len(used)/len(claims) if claims else 0, 'false_positive_count':len(claims)-len(used), 'field_checks':field_checks, 'field_correctness':sum(field_checks.values())/len(field_checks), 'evidence_coverage':sum(bool(c.get('citations')) and c.get('citation_valid',False) for c in claims)/len(claims) if claims else 0, 'duplicate_rate':duplicates/len(claims) if claims else 0, 'forbidden_candidate_indices':forbidden, 'matches':matched, 'passed':found==len(specs) and all(field_checks.values()) and len(used)==len(claims) and not forbidden and not duplicates}

def evaluate(claims):
    """One-to-one matching against fixture predicates; heuristic, not human adjudication."""
    legacy = legacy_evaluate(claims)
    used = set()
    matched = {}
    # Match candidates with the fewest possible references first, avoiding duplicate credit.
    choices = legacy['matches']
    for name in sorted(choices, key=lambda n: len(choices[n])):
        available = [i for i in choices[name] if i not in used]
        if available:
            matched[name] = available[0]
            used.add(available[0])
    tp = len(used)
    fp = len(claims) - tp
    fn = legacy['reference_events'] - tp
    redundant = sum(1 for indices in choices.values() for i in indices if i not in used)
    precision = tp / len(claims) if claims else 0
    recall = tp / legacy['reference_events']
    return {'matching_method': 'fixture predicates with one-to-one allocation; requires human semantic adjudication',
            'true_positives': tp, 'false_positives': fp, 'false_negatives': fn,
            'redundant_candidate_penalties': redundant, 'matches': matched,
            'candidate_precision': precision, 'event_recall': recall,
            'field_checks': legacy['field_checks'], 'field_correctness': legacy['field_correctness'],
            'evidence_coverage': legacy['evidence_coverage'], 'duplicate_rate': legacy['duplicate_rate'],
            'semantic_classification_correctness': None,
            'critical_unsupported_commitments': None, 'fabricated_personal_acceptance': None,
            'passed': False, 'pass_reason': 'Human semantic and commitment adjudication not yet implemented',
            'historical_metrics': legacy}


def resources():
    result = {'available_ram_bytes': psutil.virtual_memory().available, 'gpu': None}
    try:
        p = subprocess.run(['nvidia-smi', '--query-gpu=memory.free,memory.used', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5, check=True)
        result['gpu'] = p.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return result


async def snapshot(client):
    data = resources()
    try:
        response = await client.get('/api/ps'); response.raise_for_status()
        data['ollama_residency'] = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        data['ollama_error'] = str(exc)
    return data


def persist(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix='.semantic-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(result, out, indent=2, ensure_ascii=False, default=lambda x: asdict(x))
            out.flush(); os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


async def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', choices=('saved_meeting_asr.json','saved_meeting_intended.json','semantic_negative_controls.json','verdict_3_actual.json'), action='append')
    parser.add_argument('--output', type=Path, default=ROOT/'data'/'semantic_acceptance.json')
    args = parser.parse_args(argv)
    names = args.fixture or ['semantic_negative_controls.json']
    report = {'run_id': str(uuid.uuid4()), 'started_at': datetime.now(timezone.utc).isoformat(),
              'model': {'name':MODEL, 'temperature':0, 'num_ctx':4096, 'keep_alive':'5m'},
              'fixtures': {name:{'status':'incomplete'} for name in names}}
    persist(args.output, report)
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',timeout=120,trust_env=False) as client:
        for name in names:
            entry = report['fixtures'][name]
            entry.update({'status':'incomplete', 'resources': {'before_loading': await snapshot(client)}, 'diagnostics': [], 'accepted_candidates': [], 'rejected_candidates': []})
            persist(args.output, report)
            try:
                fixture=json.loads(((ROOT/'server/tests/fixtures'/name) if name == 'semantic_negative_controls.json' else (ROOT/'private-evaluation'/name)).read_text(encoding='utf-8-sig'))
                lines=[LineRevision(f'L{i}',1,text,i*1000,(i+1)*1000) for i,text in enumerate(fixture['lines'])]
                entry['resources'].setdefault('during_extraction', []).append(await snapshot(client))
                claims,entry['pipeline_metadata']=await intelligence.run(lines,'fixture',client=client,diagnostics=entry['diagnostics'])
                entry['accepted_candidates'] = claims
                entry['rejected_candidates'] = [d for d in entry['diagnostics'] if d.get('candidate') and (d.get('reason') or d.get('outcome') == 'unsupported')]
                if name == 'verdict_3_actual.json':
                    expected=json.loads((ROOT/'private-evaluation/verdict_3_expected.json').read_text(encoding='utf-8-sig'))
                    for index, claim in enumerate(claims): claim['id']=f'fixture-{index}'
                    entry['proposals']=propose(claims,'fixture')
                    entry['metrics']=score_verdict3(claims,entry['proposals'],expected,lines)
                elif name == 'semantic_negative_controls.json':
                    prohibited = [c for c in claims if c['kind'] in ('action', 'ownership_change', 'deadline_revision') or (c['kind'] == 'decision' and c['status'] == 'accepted')]
                    entry['metrics'] = {'prohibited_candidates': len(prohibited), 'candidates': len(claims), 'passed': not prohibited, 'note': 'Heuristic negative control; remaining candidates require human semantic review.'}
                else:
                    entry['metrics'] = evaluate(claims)
                entry['status'] = 'passed' if entry['metrics']['passed'] else 'failed'
                print(name, json.dumps(entry['metrics'],ensure_ascii=False),flush=True)
            except (RuntimeError, httpx.HTTPError, ValueError, OSError) as exc:
                entry['status'] = 'blocked' if 'Insufficient free RAM' in str(exc) else 'incomplete'
                entry['error'] = str(exc)
                print(f'{name}: {entry["status"]}: {exc}', file=sys.stderr, flush=True)
            finally:
                entry['rejected_candidates'] = [d for d in entry['diagnostics'] if d.get('candidate') and (d.get('reason') or d.get('outcome') == 'unsupported')]
                entry['resources']['after_fixture'] = await snapshot(client)
                if entry['diagnostics']:
                    try:
                        response = await client.post('/api/generate',json={'model':MODEL,'keep_alive':0})
                        response.raise_for_status()
                        entry['resources']['unload_request'] = 'accepted'
                    except httpx.HTTPError as exc:
                        entry['resources']['unload_request'] = str(exc)
                else:
                    entry['resources']['unload_request'] = 'not sent; extraction did not start'
                entry['resources']['after_unload'] = await snapshot(client)
                resident = entry['resources']['after_unload'].get('ollama_residency', {}).get('models')
                entry['resources']['unload_completed'] = None if resident is None else not any(m.get('name','')==MODEL or m.get('model','')==MODEL for m in resident)
                persist(args.output, report)
    print(f'Private local details: {args.output}')
    return 2 if any(e['status'] in ('blocked','incomplete') for e in report['fixtures'].values()) else (0 if all(e['status']=='passed' for e in report['fixtures'].values()) else 1)

if __name__=='__main__':
    sys.exit(asyncio.run(main()))
