"""Conservative proposed entities and explicit, transactional group review.

Model-provided task references are suggestions, never evidence of identity.
A reviewer must confirm each relationship and each promoted field.
"""
import hashlib
import json
import re
import uuid

from . import domain

TASK_EVENTS = {'request','assignment','acceptance','historical_ownership','ownership_proposal',
               'ownership_confirmation','ownership_revision','deadline_revision','deadline_acceptance',
               'completion','reopening','cancellation','rejection'}


def _key(value):
    words = re.findall(r'[^\W_]+', (value or '').casefold())
    return ' '.join(words) if len(words) >= 2 else ''


def _display_text(claim, ref):
    source = _source(claim).strip()
    event = _event_type(claim)
    if event in ('request','assignment') and ref and '_' not in ref and ' ' in ref:
        return ref
    if event == 'decision':
        match = re.search(r'\bdecided to\s+use\s+(.+?)\s+(?:instead|instant) of\s+.+?\s+as\s+(.+?)[.!?]*$', source, re.I)
        if match:
            return 'Adopt '+match.group(1)+' as '+re.sub(r'\bour\b', 'the', match.group(2), flags=re.I).strip().rstrip('.')+'.'
    if event in ('request', 'assignment'):
        match = re.search(r'\b(?:can you|will|please)\s+((?:complete|prepare|implement|build|test|deploy|deliver|review)\s+.+)', source, re.I)
        if match:
            task = re.sub(r'\s+\b(?:by|before|due)\s+[^,.!?]+', '', match.group(1), flags=re.I).strip(' .?!')
            return task[0].upper()+task[1:]+'.'
    if event in ('historical_ownership','ownership_confirmation'):
        match = re.search(r'\b(?:responsible for|handle)\s+(.+?)[.!?]*$', source, re.I)
        if match and re.search(r'\btesting\b', match.group(1), re.I):
            return 'Perform '+match.group(1).strip().rstrip('.')+'.'
    if ref and '_' not in ref and ' ' in ref:
        return ref
    text = claim.get('text') or ''
    if not re.search(r'\b\w+_\w+\b', text):
        return text
    quotes = [c.quote if hasattr(c, 'quote') else c.get('quote', '') for c in claim.get('citations', [])]
    source = ' '.join(quotes).strip()
    return source if source and not re.search(r'\b\w+_\w+\b', source) else 'Source statement requires review'


def _event_type(claim):
    return claim.get('event_type') or ('assignment' if claim.get('kind') == 'action' else claim.get('kind'))


def _source(claim):
    return ' '.join(c.quote if hasattr(c, 'quote') else c.get('quote', '') for c in claim.get('citations', []))


def _literal_deadline(value):
    return re.sub(r'^(?:by|before|due)\s+', '', (value or '').strip(), flags=re.I) or None


def _deadline_previous(source, target):
    """Extract an explicit from/to expression without resolving its calendar meaning."""
    match=re.search(r'\bfrom\s+([^\n;!?]{1,80}?)\s+to\s+'+re.escape(target)+r'(?=$|[\s,;.!?])',source,re.I)
    return match.group(1).strip(' ,') if match else None


def _field_citations(event, value):
    """Locate literal field text within validated citations; this is not entailment."""
    matches=[]
    for citation in event.get('citations',[]):
        c=citation if isinstance(citation,dict) else vars(citation)
        quote=c.get('quote',''); match=re.search(re.escape(value),quote,re.I)
        if match and isinstance(c.get('start_char'),int):
            matches.append({**c,'start_char':c['start_char']+match.start(),
                            'end_char':c['start_char']+match.end(),'quote':match.group()})
    return matches


def _uncertain_lifecycle_source(source):
    """Recognize a few explicit non-assertions; all other cases still need review."""
    text = source.strip()
    return bool(re.match(r'^(?:if|unless|suppose|assuming)\b', text, re.I)
                or re.search(r'\b(?:did not|didn\'t|do not|don\'t|never|cannot|can\'t|not)\s+(?:assign|agree|agreed|complete|finish|change|accept|accepted|move)\b', text, re.I)
                or (len(text) > 1 and text[0] in '"“' and text[-1] in '"”'))


def _action_family(claim):
    text=(_source(claim)+' '+(claim.get('text') or '')).casefold()
    if re.search(r'\b(?:test|testing|tests|verify|verification)\b',text): return 'test'
    if re.search(r'\b(?:deploy|deployment|release|rollout)\b',text): return 'deploy'
    if re.search(r'\b(?:implement|implementation|build|develop|complete|deliver)\b',text): return 'implement'
    return None


def _object_words(value):
    """Keep concrete reference words; lifecycle suffixes are not task identity."""
    stop={'the','a','an','that','this','responsibility','deadline','completion',
          'assignment','task','change','revision','acceptance','ownership','for','of'}
    return set(re.findall(r'[a-z0-9]+', (value or '').casefold()))-stop


def reduce_lifecycle(events):
    """Reduce already-related chronological events; state is a review suggestion.

    A citation establishes provenance, not semantic entailment or speaker identity.
    Pending changes are kept until a corresponding acceptance/confirmation.
    """
    state={'owner':None,'deadline':None,'original_owner':None,'original_deadline':None,
           'owner_history':[], 'deadline_history':[], 'pending_ownership':None,
           'pending_deadline':None, 'acceptance_evidence':[], 'personal_acceptance':'unknown',
           'status':'unassigned', 'conflicts':[], 'transitions':[], 'field_support':{}}
    def record(field,value,event,kind):
        entry={'value':value,'event_id':event['id'],'type':kind,'citations':event['citations']}
        state[field+'_history'].append(entry)
        state['field_support'][field]={'status':'source_present_review_required','event_ids':[event['id']],
                                       'literal_citations':_field_citations(event,value)}
    for event in events:
        kind=_event_type(event); eid=event['id']; source=_source(event)
        owner=event.get('owner'); previous=event.get('previous_owner'); deadline=_literal_deadline(event.get('deadline'))
        transition={'event_id':eid,'type':kind,'citations':event['citations'],'state':'observed'}
        if _uncertain_lifecycle_source(source) or (kind=='deadline_acceptance' and re.search(r'\b(?:disagree|decline|reject)\b',source,re.I)):
            transition['state']='unresolved_non_assertion'
            state['transitions'].append(transition)
            continue
        if kind in ('request','assignment'):
            if owner:
                if state['owner'] and state['owner'].casefold()!=owner.casefold():
                    state['conflicts'].append({'type':'conflicting_assignments','event_id':eid,'value':owner})
                else:
                    state['owner']=owner; state['original_owner']=state['original_owner'] or owner
                    state['status']='assigned'; record('owner',owner,event,kind)
            if deadline:
                if state['deadline'] and state['deadline'].casefold()!=deadline.casefold():
                    state['conflicts'].append({'type':'conflicting_deadlines','event_id':eid,'value':deadline})
                elif not state['deadline']:
                    state['deadline']=deadline; state['original_deadline']=deadline; record('deadline',deadline,event,kind)
        elif kind=='historical_ownership':
            value=previous or owner
            if value:
                state['original_owner']=state['original_owner'] or value
                record('owner',value,event,kind)
                state['field_support']['previous_owner']={'status':'source_present_review_required','event_ids':[eid]}
        elif kind in ('ownership_proposal','ownership_revision'):
            if not owner:
                target=re.search(r'\bto\s+([A-Z][\w-]+)\b',source)
                if target: owner=target.group(1)
            pending_owner=state['pending_ownership']
            if pending_owner and pending_owner['value'] and owner and pending_owner['value'].casefold()!=owner.casefold():
                state['conflicts'].append({'type':'conflicting_ownership_proposals','event_id':eid,'value':owner})
                transition['state']='unresolved'
            else:
                state['pending_ownership']={'value':owner,'event_id':eid,'citations':event['citations']}; transition['state']='proposed'
        elif kind=='ownership_confirmation' and owner:
            pending_owner=state['pending_ownership']
            if pending_owner and pending_owner['value'] and pending_owner['value'].casefold()!=owner.casefold():
                state['conflicts'].append({'type':'conflicting_ownership_confirmation','event_id':eid,'value':owner})
                transition['state']='unresolved'
            elif state['owner'] and state['owner'].casefold()!=owner.casefold() and not pending_owner:
                state['conflicts'].append({'type':'unlinked_ownership_change','event_id':eid,'value':owner})
            else:
                state['owner']=owner; state['status']='assigned'; state['personal_acceptance']='unknown'
                record('owner',owner,event,kind); state['pending_ownership']=None; transition['state']='confirmed'
        elif kind=='deadline_revision' and deadline:
            # An explicitly stated from/to relationship is retained as evidence.
            previous_deadline=_deadline_previous(source,deadline)
            match=None if previous_deadline else re.search(r'\bfrom\s+([\w-]+)\s+to\s+([\w-]+)',source,re.I)
            if match and match.group(2).casefold()!=deadline.casefold():
                state['conflicts'].append({'type':'deadline_revision_target_mismatch','event_id':eid,'value':deadline})
                transition['state']='unresolved'
            elif (previous_deadline or match) and state['deadline'] and (previous_deadline or match.group(1)).casefold()!=state['deadline'].casefold():
                state['conflicts'].append({'type':'conflicting_deadline_revision','event_id':eid,'value':deadline})
                transition['state']='unresolved'
            else:
                if (previous_deadline or match) and not state['deadline']:
                    old=previous_deadline or match.group(1)
                    state['deadline']=old; state['original_deadline']=old
                    record('deadline',old,event,'previous_deadline')
                if state['pending_deadline'] and state['pending_deadline']['value'].casefold()!=deadline.casefold():
                    state['conflicts'].append({'type':'conflicting_deadline_proposals','event_id':eid,'value':deadline})
                    transition['state']='unresolved'
                    state['transitions'].append(transition)
                    continue
                state['pending_deadline']={'value':deadline,'event_id':eid,'citations':event['citations']}; transition['state']='proposed'
                if (re.match(r'^\s*(?:move|change|reschedule)\b',source,re.I) or re.search(r'\b(?:agreed|decided)\s+to\s+(?:move|change|shift|reschedule)\b',source,re.I)) and not re.search(r'\b(?:if|might|could|suggest|propose|reject|decline)\w*\b',source,re.I):
                    state['deadline']=deadline; record('deadline',deadline,event,kind)
                    state['pending_deadline']=None; transition['state']='direct_instruction_review_required'
        elif kind=='deadline_acceptance':
            state['acceptance_evidence'].append(eid)
            pending=state['pending_deadline']
            stated=re.search(r'\b(?:by|before|until)\s+([\w-]+)',source,re.I)
            accepted=deadline
            unresolved_phrase=False
            if not accepted and stated and pending:
                if re.search(r'\b(?:by|before|until)\s+'+re.escape(pending['value'])+r'(?=\W|$)',source,re.I):
                    accepted=pending['value']
                elif len(pending['value'].split())==1:
                    accepted=stated.group(1)
                else:
                    unresolved_phrase=True
            if pending and unresolved_phrase:
                state['conflicts'].append({'type':'ambiguous_deadline_acceptance','event_id':eid,'value':None})
                transition['state']='unresolved'
            elif pending and accepted and pending['value'].casefold()!=accepted.casefold():
                state['conflicts'].append({'type':'conflicting_deadline_acceptance','event_id':eid,'value':accepted})
                transition['state']='unresolved'
            elif pending and (accepted or re.search(r'\b(?:agree(?:d)?|accept(?:ed)?|yes|confirmed|sounds good)\b',source,re.I)):
                state['deadline']=pending['value']; record('deadline',pending['value'],event,kind)
                state['field_support']['deadline']['event_ids']=[pending['event_id'],eid]
                state['pending_deadline']=None; transition['state']='confirmed'
            elif pending:
                transition['state']='unresolved'
        elif kind=='acceptance': state['acceptance_evidence'].append(eid)
        elif kind=='rejection':
            if state['pending_ownership'] and not state['pending_deadline']: state['pending_ownership']=None; transition['state']='rejected'
            elif state['pending_deadline'] and not state['pending_ownership']: state['pending_deadline']=None; transition['state']='rejected'
            elif state['pending_ownership'] and state['pending_deadline']:
                # Only an explicit field reference disambiguates a rejection when
                # both changes are pending. Generic 'no' must leave both intact.
                owner_ref=bool(re.search(r'\b(?:owner|ownership|transfer|assignee)\b', source, re.I))
                deadline_ref=bool(re.search(r'\b(?:deadline|due date|due time)\b', source, re.I))
                if owner_ref and not deadline_ref:
                    state['pending_ownership']=None; transition['state']='rejected'
                elif deadline_ref and not owner_ref:
                    state['pending_deadline']=None; transition['state']='rejected'
                else: transition['state']='unresolved'
            else: transition['state']='unresolved'
        elif kind=='completion': state['status']='completed'
        elif kind=='reopening':
            if state['status']=='completed':
                state['status']='assigned' if state['owner'] else 'unassigned'
                transition['state']='reopened_review_required'
            else:
                transition['state']='unresolved'
        elif kind=='cancellation': state['status']='cancelled'
        state['transitions'].append(transition)
    state['field_support'].update({'event_type':{'status':'heuristic_review_required'},
        'task_identity':{'status':'suggested_review_required'}, 'speaker_identity':{'status':'unverified'},
        'citation':{'status':'source_reference_only'}, 'lifecycle_transition':{'status':'suggested_review_required'},
        'personal_acceptance':{'status':'unknown'}, 'human_review':{'status':'pending'}})
    if state['original_deadline']:
        state['field_support']['previous_deadline']={'status':'source_present_review_required','event_ids':[state['deadline_history'][0]['event_id']]}
    return state


def propose(claims, version):
    """Propose exact-reference relationships, conservatively handling generic refs."""
    groups=[]; by_key={}; generic={}
    for claim in claims:
        if not claim.get('id') or not claim.get('citations') or claim.get('human_review_status')=='rejected': continue
        event=_event_type(claim)
        if event not in TASK_EVENTS and event!='decision': continue
        ref=claim.get('task_reference'); key=_key(ref) if event in TASK_EVENTS else ''
        group=None
        if key:
            options=by_key.get(key,[])
            family=_action_family(claim) if event in ('request','assignment','ownership_confirmation','historical_ownership') else None
            eligible=[g for g in options if not family or not g.get('_action_family') or family==g['_action_family']]
            if event in ('request','assignment') and claim.get('owner'):
                eligible=[g for g in eligible if not any(_event_type(e) in ('request','assignment') and e.get('owner') and e['owner'].casefold()!=claim['owner'].casefold() for e in g['events'])]
            if len(eligible)==1: group=eligible[0]
        # Match lifecycle references to an existing concrete object only when
        # there is exactly one compatible candidate. The link stays reviewable.
        if group is None and event in ('deadline_revision','deadline_acceptance','ownership_proposal','ownership_confirmation'):
            words=_object_words(ref)
            candidates=[]
            for candidate in groups:
                if candidate['kind'] != 'commitment': continue
                anchor=candidate.get('_object_words',set())
                family=_action_family(claim)
                if len(words)>=2 and len(anchor)>=2 and (words <= anchor or anchor <= words) and (not family or not candidate.get('_action_family') or family==candidate['_action_family']):
                    candidates.append(candidate)
            if len(candidates)==1: group=candidates[0]
        if group is None and event=='deadline_acceptance' and not _object_words(ref) and re.search(r'\b(?:the|this|that)\s+new\s+deadline\b',_source(claim),re.I):
            stated=re.search(r'\b(?:by|before|until)\s+([\w-]+)',_source(claim),re.I)
            value=_literal_deadline(claim.get('deadline')) or (stated.group(1) if stated else None)
            pending=[]
            for candidate in groups:
                if candidate['kind']!='commitment': continue
                proposed=reduce_lifecycle(candidate['events']).get('pending_deadline')
                if proposed and value and proposed['value'].casefold()==value.casefold(): pending.append(candidate)
            anchors=[g for g in groups if g['kind']=='commitment' and any(_event_type(e) in ('request','assignment','ownership_confirmation') for e in g['events'])]
            if len(pending)==1 and anchors and anchors[-1] is pending[0]: group=pending[0]
        # A single generic reference is insufficient by itself. A historical
        # event and confirmation must share concrete task words; an intervening
        # pronominal proposal is attached only as a reviewable relationship.
        generic_key=' '.join(re.findall(r'[^\W_]+',(ref or '').casefold())) if not key and event in TASK_EVENTS else ''
        if generic_key and event in ('historical_ownership','ownership_proposal','ownership_confirmation'):
            candidates=generic.get(generic_key,[])
            if event=='ownership_proposal' and len(candidates)==1 and re.search(r'\b(?:that|this)\s+responsibility\b',_source(claim),re.I): group=candidates[0]
            elif event=='ownership_confirmation':
                words=set(re.findall(r'[a-z]+',_source(claim).casefold()))-{'will','now','handle','the','was','originally','responsible','for','and'}
                matching=[g for g in candidates if len(words & g.get('_anchor_words',set()))>=2]
                if len(matching)==1: group=matching[0]
        if group is None:
            group={'version_id':version,'kind':'decision' if event=='decision' else 'commitment',
                   'text':_display_text(claim,ref),'task_reference':ref,'normalized_task_identity':key,
                   'events':[],'uncertainties':['Interpretations and relationships require human review.']}
            if event in ('deadline_revision','deadline_acceptance','ownership_proposal','ownership_confirmation','completion','reopening','rejection'):
                group['unresolved_relationship']=True
                group['uncertainties'].append('Relationship to a responsibility is unresolved; inspect evidence before linking.')
            groups.append(group)
            if key:
                group['_action_family']=_action_family(claim) if event in ('request','assignment','ownership_confirmation','historical_ownership') else None
                by_key.setdefault(key,[]).append(group)
            if generic_key and event=='historical_ownership':
                group['_anchor_words']=set(re.findall(r'[a-z]+',_source(claim).casefold()))-{'was','originally','responsible','for','the','and'}
                generic.setdefault(generic_key,[]).append(group)
            object_source=ref or (re.search(r'\bresponsible for\s+(.+?)[.!?]*$',_source(claim),re.I) or [None,''])[1]
            group['_object_words']=_object_words(object_source)
        if key and group not in by_key.get(key,[]):
            by_key.setdefault(key,[]).append(group)
        group['events'].append(claim)
    groups=[g for g in groups if g['kind']=='decision' or any(_event_type(c) in ('request','assignment','ownership_confirmation','ownership_revision','deadline_revision','deadline_acceptance','ownership_proposal','completion','reopening','rejection') for c in g['events'])]
    for group in groups:
        if any(_event_type(c) in ('request','assignment') for c in group['events']): group.pop('unresolved_relationship',None)
        group.pop('_anchor_words',None)
        group.pop('_action_family',None)
        group.pop('_object_words',None)
        if group['kind']=='commitment':
            group.update(reduce_lifecycle(group['events']))
            if group.get('unresolved_relationship') and not any(_event_type(c) in ('request','assignment') for c in group['events']):
                group.update({'owner':None,'deadline':None,'status':'unassigned'})
        else:
            group.update({'owner':None,'deadline':None,'owner_history':[],'deadline_history':[], 'personal_acceptance':None,
                          'status':'confirmed' if group['events'][0].get('status')=='accepted' and not _uncertain_lifecycle_source(_source(group['events'][0])) else 'proposed'})
        # Stable while related events are added; changing the anchor still requires refresh.
        group['id']=hashlib.sha256((version+':'+group['kind']+':'+group['events'][0]['id']).encode()).hexdigest()
        group['review_state']='unreviewed' if any(c.get('human_review_status','unreviewed')=='unreviewed' for c in group['events']) else 'reviewed'
    return groups


def review_group(store, session, version, group_id, selected_ids, rejected_ids, state):
    """Promote only reviewer-selected evidence and fields in a single transaction."""
    if not isinstance(selected_ids, list) or not selected_ids or len(selected_ids) != len(set(selected_ids)):
        raise ValueError('Select distinct supporting events.')
    if not isinstance(rejected_ids, list) or set(selected_ids) & set(rejected_ids) or len(rejected_ids) != len(set(rejected_ids)):
        raise ValueError('Invalid rejected events.')
    if not isinstance(state, dict) or set(state) != {'kind','text','owner','deadline','status'}:
        raise ValueError('Confirm the proposed type, text, owner, deadline and status.')
    if state['kind'] not in ('decision','commitment') or not isinstance(state['text'],str) or not state['text'].strip() or len(state['text']) > 2000:
        raise ValueError('Invalid entity.')
    for field in ('owner','deadline'):
        if state[field] is not None and (not isinstance(state[field],str) or not state[field].strip() or len(state[field])>200): raise ValueError('Invalid '+field)
    valid_status = {'decision':{'confirmed','proposed','rejected'},'commitment':{'assigned','unassigned','proposed','completed','cancelled'}}
    if state['status'] not in valid_status[state['kind']] or (state['kind']=='commitment' and state['status']=='assigned' and not state['owner']):
        raise ValueError('Invalid lifecycle state.')
    if state['kind']=='decision' and (state['owner'] or state['deadline']): raise ValueError('Decision owner and deadline are not supported.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
        if not selected or selected[0] != version: raise domain.Conflict('Transcript revision changed.')
        claims=store.canonical_events(session,version)
        group=next((g for g in propose(claims,version) if g['id']==group_id),None)
        if not group: raise domain.Conflict('Proposal changed; refresh and review again.')
        if group.get('unresolved_relationship') and not any(_event_type(e) in ('request','assignment') for e in group['events']):
            raise domain.Conflict('This relationship is unresolved; link evidence to an existing record or reject it.')
        available={c['id']:c for c in group['events']}
        if not set(selected_ids + rejected_ids) <= set(available): raise domain.Conflict('Event is outside the proposal.')
        if any(c.get('human_review_status') == 'approved' for c in available.values()):
            raise domain.Conflict('This proposal already has an approved event; use the existing record.')
        for event_id in selected_ids + rejected_ids:
            if available[event_id].get('human_review_status') != 'unreviewed': raise domain.Conflict('An event has already been reviewed.')
            ev=domain.event_evidence(store,event_id)
            if ev['stale'] or not ev['citation_valid']: raise domain.Conflict('Evidence is stale or invalid.')
        evidence=' '.join(c['quote'] for eid in selected_ids for c in available[eid]['citations']).casefold()
        for field in ('owner','deadline'):
            if state[field] and state[field].casefold() not in evidence: raise ValueError(field+' must appear in selected source evidence.')
        for (existing_payload,) in store.db.execute('SELECT state_json FROM domain_entities WHERE session_id=? AND version_id=? AND kind=?',(session,version,state['kind'])):
            existing=json.loads(existing_payload)
            if (existing.get('review_state')=='approved' and
                    ((_key(state['text']) and _key(existing.get('text'))==_key(state['text'])) or
                     (group.get('normalized_task_identity') and existing.get('normalized_task_identity')==group['normalized_task_identity'] and
                      _action_family({'text':existing.get('text',''),'citations':[]})==_action_family({'text':state['text'],'citations':[]})))):
                raise domain.Conflict('A matching reviewed record already exists; inspect it before creating another.')
        anchor=selected_ids[0]
        if store.db.execute('SELECT 1 FROM domain_entities WHERE event_id IN (%s)' % ','.join('?'*len(selected_ids)),selected_ids).fetchone():
            raise domain.Conflict('An event has already been promoted.')
        entity_id=uuid.uuid4().hex
        entity={**state,'text':state['text'].strip(),'normalized_task_identity':group.get('normalized_task_identity'),'personal_acceptance':'unknown' if state['kind']=='commitment' else None,
                'review_state':'approved','citations':[c for eid in selected_ids for c in available[eid]['citations']],
                'lifecycle_events':[{'event_id':eid,'type':available[eid].get('event_type',available[eid].get('kind'))} for eid in selected_ids],
                'owner_history':[h for h in group['owner_history'] if h['event_id'] in selected_ids],
                'deadline_history':[h for h in group['deadline_history'] if h['event_id'] in selected_ids]}
        payload=json.dumps(entity,ensure_ascii=False)
        store.db.execute('INSERT INTO domain_entities(id,kind,event_id,session_id,version_id,state_json,revision) VALUES (?,?,?,?,?,?,1)',(entity_id,state['kind'],anchor,session,version,payload))
        store.db.execute('INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason) VALUES (?,?,1,?,?,?)',(uuid.uuid4().hex,entity_id,anchor,payload,'Grouped human review'))
        for event_id in selected_ids + rejected_ids:
            new='approved' if event_id in selected_ids else 'rejected'
            store.db.execute('UPDATE canonical_events SET review_state=? WHERE id=?',(new,event_id))
            store.db.execute('INSERT INTO review_actions(id,event_id,previous_state,new_state,correction_json) VALUES (?,?,?,?,?)',
                             (uuid.uuid4().hex,event_id,'unreviewed',new,json.dumps({'group_id':group_id,'linked_entity_id':entity_id,'confirmed_state':state},ensure_ascii=False)))
        # Preserve every selected source link, without implying it independently proves each field.
        for revision,event_id in enumerate(selected_ids[1:],2):
            store.db.execute('INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason) VALUES (?,?,?,?,?,?)',(uuid.uuid4().hex,entity_id,revision,event_id,payload,'Confirmed related evidence'))
        if len(selected_ids)>1: store.db.execute('UPDATE domain_entities SET revision=? WHERE id=?',(len(selected_ids),entity_id))
    return entity_id

def reject_group(store, session, version, group_id, event_ids):
    if not isinstance(event_ids,list) or not event_ids or len(event_ids)!=len(set(event_ids)):
        raise ValueError('Select distinct events to reject.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
        if not selected or selected[0]!=version: raise domain.Conflict('Transcript revision changed.')
        group=next((g for g in propose(store.canonical_events(session,version),version) if g['id']==group_id),None)
        if not group: raise domain.Conflict('Proposal changed; refresh.')
        available={c['id']:c for c in group['events']}
        if not set(event_ids)<=set(available): raise domain.Conflict('Event is outside the proposal.')
        for event_id in event_ids:
            if available[event_id].get('human_review_status')!='unreviewed': raise domain.Conflict('An event has already been reviewed.')
            ev=domain.event_evidence(store,event_id)
            if ev['stale'] or not ev['citation_valid']: raise domain.Conflict('Evidence is stale or invalid.')
        for event_id in event_ids:
            store.db.execute("UPDATE canonical_events SET review_state='rejected' WHERE id=?",(event_id,))
            store.db.execute('INSERT INTO review_actions(id,event_id,previous_state,new_state,correction_json) VALUES (?,?,?,?,?)',
                (uuid.uuid4().hex,event_id,'unreviewed','rejected',json.dumps({'group_id':group_id})))
    return len(event_ids)

def link_group(store, session, version, group_id, entity_id, expected_revision, selected_ids, changes):
    """Explicitly link selected evidence to a reviewed entity atomically."""
    if not selected_ids or len(set(selected_ids)) != len(selected_ids): raise ValueError('Select distinct events.')
    if not isinstance(changes,dict) or not set(changes) <= {'owner','deadline'}: raise ValueError('Invalid changes.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
        if not selected or selected[0]!=version: raise domain.Conflict('Transcript revision changed.')
        group=next((g for g in propose(store.canonical_events(session,version),version) if g['id']==group_id),None)
        if not group: raise domain.Conflict('Proposal changed; refresh.')
        available={c['id']:c for c in group['events']}
        if not set(selected_ids)<=set(available): raise domain.Conflict('Event is outside the proposal.')
        row=store.db.execute('SELECT kind,state_json,revision,version_id FROM domain_entities WHERE id=? AND session_id=?',(entity_id,session)).fetchone()
        if not row or row[0]!=group['kind'] or row[2]!=expected_revision or row[3]!=version: raise domain.Conflict('Reviewed entity changed or is unavailable.')
        state=json.loads(row[1])
        current=next((e for e in domain.entities(store,session=session) if e['id']==entity_id),None)
        if state.get('review_state')!='approved' or not current or current.get('stale'): raise domain.Conflict('Reviewed entity evidence is stale.')
        for eid in selected_ids:
            if available[eid].get('human_review_status')!='unreviewed': raise domain.Conflict('An event has already been reviewed.')
            evidence=domain.event_evidence(store,eid)
            if evidence['stale'] or not evidence['citation_valid']: raise domain.Conflict('Evidence is stale or invalid.')
        evidence=' '.join(_source(available[eid]) for eid in selected_ids).casefold()
        for field,value in changes.items():
            if row[0]!='commitment' or not isinstance(value,str) or not value.strip() or value.strip().casefold() not in evidence: raise ValueError('Changed values must appear in selected evidence.')
            old=state.get(field); value=value.strip()
            source_id=next(eid for eid in selected_ids if value.casefold() in _source(available[eid]).casefold())
            state.setdefault(field+'_history',[]).append({'value':value,'previous_value':old,'event_id':source_id,'type':'reviewed_revision'})
            state[field]=value
            if field=='owner' and old!=value: state['personal_acceptance']='unknown'; state['status']='assigned'
        state.setdefault('lifecycle_events',[]).extend({'event_id':eid,'type':_event_type(available[eid])} for eid in selected_ids)
        revision=row[2]
        for eid in selected_ids:
            revision+=1; payload=json.dumps(state,ensure_ascii=False)
            store.db.execute('INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason) VALUES (?,?,?,?,?,?)',(uuid.uuid4().hex,entity_id,revision,eid,payload,'Grouped evidence linked by reviewer'))
            store.db.execute("UPDATE canonical_events SET review_state='approved' WHERE id=?",(eid,))
            store.db.execute('INSERT INTO review_actions(id,event_id,previous_state,new_state,correction_json) VALUES (?,?,?,?,?)',(uuid.uuid4().hex,eid,'unreviewed','approved',json.dumps({'group_id':group_id,'linked_entity_id':entity_id,'changes':changes},ensure_ascii=False)))
        store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(payload,revision,entity_id))
    return revision
