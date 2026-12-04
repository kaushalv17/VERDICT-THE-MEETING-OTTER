"""Conservative evidence retrieval for historical questions; no generated answer."""
import re
from . import search, domain

STOP={'what','which','who','when','where','why','how','did','does','do','we','the','a','an','in','on','to','of','was','were','is','are','our','us','i','for','and','or','previously','currently','current','decide','decided','decision','decisions','own','owns','owner','changed','change','deadline','deadlines','meeting','meetings','discussed','responsibility','responsibilities'}
STOP |= {'all','show','list','are','outstanding','unresolved','open','issues','issue','audit','findings','finding','commitment','commitments','tasks','task','still','previous','prior','original','owners','history','historical','superseded','need','attention','since','completed','reopened','replaced','replace','requires','clarification','made','because'}


def retrieve(store,question):
    words=[w for w in re.findall(r'\w+',question.lower()) if len(w)>1 and w not in STOP][:8]
    wants_history=bool(re.search(r'\b(previous|previously|prior|original|before|history|historical|transferred|transfer|superseded|replaced|changed|reopened)\b',question,re.I))
    wants_audit=bool(re.search(r'\b(?:audit|issues|issue|unresolved|findings|clarification)\b',question,re.I))
    completed=bool(re.search(r'\bcompleted\b',question,re.I)); reopened=bool(re.search(r'\breopened\b',question,re.I))
    changes=bool(re.search(r'\b(?:changed|changes)\b',question,re.I))
    generic_kind='commitment' if re.search(r'\b(?:commitments?|responsibilities|tasks?|owners?|deadlines?)\b',question,re.I) else 'decision' if re.search(r'\bdecisions?\b',question,re.I) else None
    if not words and not generic_kind and not wants_audit and not changes: return {'status':'insufficient_evidence','results':[],'message':'No searchable subject was identified.'}
    matches=search.search(store,' '.join(words)) if words else []
    if not matches and len(words)>1:
        found={}
        for word in words[:4]:
            for result in search.search(store,word):
                key=(result['kind'],result['source_id']); found.setdefault(key,result)
        matches=list(found.values())
    records={r['id']:r for r in domain.entities(store) if not r['stale'] and r['review_state']=='approved'}
    output=[]
    if not words and (generic_kind or changes):
        for entity in records.values():
            if generic_kind and entity['kind']!=generic_kind: continue
            if completed and entity['status']!='completed': continue
            if reopened and not (entity['status'] not in ('completed','cancelled','rejected') and any(h['state'].get('status')=='completed' for h in entity['history'][:-1])): continue
            states={tuple((h['state'].get(k) or '') for k in ('text','owner','deadline','status')) for h in entity['history']}
            if changes and len(states)<2 and not entity.get('superseded_by'): continue
            if not wants_history and not completed and entity['status'] in ('superseded','completed','cancelled','rejected'): continue
            sources={entity['session_id'],*(entry['session_id'] for entry in entity['history'])}
            if not all(store.db.execute('SELECT 1 FROM sessions WHERE id=? AND archived=0',(sid,)).fetchone() for sid in sources): continue
            title=store.db.execute('SELECT title FROM sessions WHERE id=?',(entity['session_id'],)).fetchone()
            matches.append({'kind':entity['kind'],'session_id':entity['session_id'],'source_id':entity['id'],
                            'timestamp_ms':None,'snippet':entity['text'],'meeting_title':title[0]})
    if wants_audit:
        for sid,title in store.db.execute('SELECT id,title FROM sessions WHERE archived=0 ORDER BY rowid DESC LIMIT 100').fetchall():
            for issue in domain.audit(store,sid)['issues']:
                if issue.get('entity_id'):
                    entity=records.get(issue['entity_id'])
                    if not entity or not all(store.db.execute('SELECT 1 FROM sessions WHERE id=? AND archived=0',(entry['session_id'],)).fetchone() for entry in entity['history']): continue
                if words and not any(word in issue['task'].casefold() for word in words): continue
                output.append({'kind':'audit_finding','session_id':sid,'source_id':issue.get('event_id') or sid,
                               'meeting_title':title,'timestamp_ms':None,'snippet':issue['task'],
                               'finding_type':issue['type'],'review_label':'unreviewed suggestion' if issue.get('proposal_id') or issue['type'].startswith('unreviewed') else 'audit finding',
                               'source_event_id':issue.get('event_id'),'source_kind':'source_event'})
                if len(output)>=20: break
            if len(output)>=20: break
    for match in matches[:20]:
        result=dict(match)
        if match['kind'] in ('decision','commitment'):
            entity=records.get(match['source_id'])
            if not entity: continue
            # Apply lifecycle constraints to subject-specific FTS hits too.
            if completed and entity['status']!='completed': continue
            if reopened and not (entity['status'] not in ('completed','cancelled','rejected') and any(h['state'].get('status')=='completed' for h in entity['history'][:-1])): continue
            if not wants_history and not completed and entity['status'] in ('superseded','completed','cancelled','rejected'): continue
            result['record']={k:entity.get(k) for k in ('text','status','owner','deadline','personal_acceptance','revision')}
            result['source_event_id']=entity['history'][-1]['event_id']
            result['source_kind']=entity['history'][-1]['source_kind']
        output.append(result)
        if wants_history and match['kind'] in ('decision','commitment'):
            successor=records.get(entity.get('superseded_by'))
            if successor and not any(r.get('source_id')==successor['id'] for r in output):
                source_sessions={successor['session_id'],*(entry['session_id'] for entry in successor['history'])}
                visible=all(store.db.execute('SELECT 1 FROM sessions WHERE id=? AND archived=0',(sid,)).fetchone() for sid in source_sessions)
                if visible:
                    title=store.db.execute('SELECT title FROM sessions WHERE id=?',(successor['session_id'],)).fetchone()
                    output.append({'kind':'decision','session_id':successor['session_id'],'source_id':successor['id'],
                        'meeting_title':title[0], 'timestamp_ms':None,'snippet':'Reviewed replacement decision',
                        'record':{k:successor.get(k) for k in ('text','status','owner','deadline','personal_acceptance','revision')},
                        'source_event_id':successor['history'][-1]['event_id'],'source_kind':successor['history'][-1]['source_kind']})
            for revision in entity['history'][:-1]:
                state=revision['state']
                meeting=store.db.execute('SELECT title FROM sessions WHERE id=?',(revision['session_id'],)).fetchone()
                output.append({'kind':match['kind'],'session_id':revision['session_id'],'source_id':entity['id'],
                               'meeting_title':meeting[0] if meeting else 'Meeting unavailable','timestamp_ms':None,
                               'snippet':'Historical reviewed revision', 'historical_revision':revision['revision'],
                               'record':{k:state.get(k) for k in ('text','status','owner','deadline','personal_acceptance')},
                               'source_event_id':revision['event_id'],'source_kind':revision['source_kind']})
    explanation=' A reason is unavailable unless it is explicitly stated in the cited source; none is inferred.' if re.match(r'^\s*why\b',question,re.I) else ''
    if changes: explanation+=' These are reviewed revisions, not an automatically determined comparison with the previous meeting.'
    return {'status':'sources_found' if output else 'insufficient_evidence','results':output,
            'message':('These are retrieved sources, not a synthesized answer. Review each source and its revision.' if output else 'No matching current sources were found.')+explanation}
