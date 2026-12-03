"""Conservative evidence retrieval for historical questions; no generated answer."""
import re
from . import search, domain

STOP={'what','which','who','when','where','why','how','did','does','do','we','the','a','an','in','on','to','of','was','were','is','are','our','us','i','for','and','or','previously','currently','current','decide','decided','decision','decisions','own','owns','owner','changed','change','deadline','deadlines','meeting','meetings','discussed','responsibility','responsibilities'}


def retrieve(store,question):
    words=[w for w in re.findall(r'\w+',question.lower()) if len(w)>1 and w not in STOP][:8]
    if not words: return {'status':'insufficient_evidence','results':[],'message':'No searchable subject was identified.'}
    matches=search.search(store,' '.join(words))
    if not matches and len(words)>1:
        found={}
        for word in words[:4]:
            for result in search.search(store,word):
                key=(result['kind'],result['source_id']); found.setdefault(key,result)
        matches=list(found.values())
    records={r['id']:r for r in domain.entities(store) if not r['stale'] and r['review_state']=='approved'}
    output=[]
    for match in matches[:20]:
        result=dict(match)
        if match['kind'] in ('decision','commitment'):
            entity=records.get(match['source_id'])
            if not entity: continue
            result['record']={k:entity.get(k) for k in ('text','status','owner','deadline','personal_acceptance','revision')}
            result['source_event_id']=entity['history'][-1]['event_id']
            result['source_kind']=entity['history'][-1]['source_kind']
        output.append(result)
    return {'status':'sources_found' if output else 'insufficient_evidence','results':output,
            'message':'These are retrieved sources, not a synthesized answer. Review each source and its revision.' if output else 'No matching current sources were found.'}
