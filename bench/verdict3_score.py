"""Independent verdict-3 reference scorer. Matching is heuristic; inspect disputed matches."""
import re


def norm(s): return ' '.join(re.findall(r'[a-z0-9]+', (s or '').casefold()))


def quote(c):
    return ' '.join(x.quote if hasattr(x,'quote') else x.get('quote','') for x in c.get('citations',[]))


def score(claims, groups, expected, lines=None):
    used=set(); event_matches={}
    for reference in expected['events']:
        for i,c in enumerate(claims):
            evidence=norm(quote(c)); target=norm(reference['source'])
            if i not in used and evidence and (evidence in target or target in evidence):
                used.add(i); event_matches[reference['id']]={'index':i,'type_correct':c.get('event_type',c.get('kind'))==reference['kind']}; break
    correct=sum(x['type_correct'] for x in event_matches.values())
    consequential=len(expected['events']); false_positives=len(claims)-correct
    matches={}; used_groups=set()
    references=[('decision',x) for x in expected['decisions']]+[('commitment',x) for x in expected['commitments']]
    stop={'the','to','as','a','of','instead','primary','complete'}
    for index,(kind,ref) in enumerate(references):
        target=set(norm(ref.get('text') or ref.get('task')).split())-stop
        options=[]
        for i,g in enumerate(groups):
            words=set(norm(g.get('text')).split())-stop
            overlap=len(target & words)/max(1,len(target))
            if i not in used_groups and g.get('kind')==kind and overlap>=0.5: options.append((overlap,i))
        if options:
            _,i=max(options); used_groups.add(i); matches[index]=i
    checks=[]
    for index,(_,ref) in enumerate(references):
        g=groups[matches[index]] if index in matches else {}
        owners=[norm(x.get('value')) for x in g.get('owner_history',[])]
        deadlines=[norm(x.get('value')) for x in g.get('deadline_history',[])]
        checks.append({'matched':index in matches,
          'current_owner':norm(g.get('owner'))==norm(ref.get('current_owner',ref.get('requested_owner'))) if 'task' in ref else None,
          'previous_owner':norm(ref['previous_owner_asr']) in owners if ref.get('previous_owner_asr') else None,
          'current_deadline':norm(g.get('deadline'))==norm(ref.get('current_deadline',ref.get('deadline'))) if 'task' in ref else None,
          'previous_deadline':norm(ref['initial_deadline']) in deadlines if ref.get('initial_deadline') else None,
          'identity_unverified':g.get('personal_acceptance')=='unknown' if 'task' in ref else None})
    keys=[(g.get('kind'),norm((g.get('task_reference') or g.get('text') or '').replace('_',' '))) for g in groups]
    duplicate_count=len(keys)-len(set(keys))
    by_line={line.line_id:line for line in lines or []}
    def valid_evidence(claim):
        if lines is None: return None
        citations=claim.get('citations',[])
        if not citations: return False
        for cite in citations:
            get=(lambda field:getattr(cite,field)) if hasattr(cite,'line_id') else cite.get
            line=by_line.get(get('line_id')); start=get('start_char'); end=get('end_char')
            if not line or not isinstance(start,int) or not isinstance(end,int) or not 0<=start<end<=len(line.text) or line.text[start:end]!=get('quote'): return False
        return True
    relation_checks={}
    for label,names in {'authentication':['request','acceptance','deadline_revision','deadline_acceptance'],
                        'database_testing':['historical_owner','transfer_proposal','transfer_confirmation']}.items():
        if all(name in event_matches for name in names):
            ids={claims[event_matches[name]['index']].get('id') for name in names}
            relation_checks[label]=any(ids <= {event.get('id') for event in group.get('events',[])} for group in groups)
        else: relation_checks[label]=False
    return {'matching_method':'one-to-one source and task-token heuristic; disputed matches require human adjudication',
      'event_level':{'reference_events':consequential,'matched_sources':len(used),'correct_type':correct,'precision':correct/len(claims) if claims else None,'recall':correct/consequential if consequential else None,'false_positives':false_positives,'unmatched_candidates':[{'index':i,'event_type':c.get('event_type',c.get('kind')),'source':quote(c)} for i,c in enumerate(claims) if i not in used],'missing_consequential':consequential-correct,'ambiguous_candidates':sum(c.get('verification',{}).get('outcome')=='ambiguous' for c in claims),'evidence_valid':sum(valid_evidence(c) is True for c in claims) if lines is not None else None,'matches':event_matches},
      'entity_level':{'expected_decisions':len(expected['decisions']),'actual_decisions':sum(g.get('kind')=='decision' for g in groups),'expected_commitments':len(expected['commitments']),'actual_commitments':sum(g.get('kind')=='commitment' for g in groups),'matched':len(matches),'unmatched_entities':len(groups)-len(used_groups),'duplicate_entities':duplicate_count,'matches':matches,'field_checks':checks,'unsupported_acceptance':sum(g.get('personal_acceptance') not in (None,'unknown') for g in groups),'lifecycle_relationship_checks':relation_checks},
      'passed':False,'pass_reason':'Model results and uncertain relationship matches require human semantic adjudication.'}
