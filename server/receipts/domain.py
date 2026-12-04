"""Reviewed decision and commitment records, linked to immutable source events."""
import json
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS domain_entities (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('decision','commitment')),
 event_id TEXT NOT NULL UNIQUE REFERENCES canonical_events(id),
 session_id TEXT NOT NULL REFERENCES sessions(id), version_id TEXT NOT NULL REFERENCES transcript_versions(id),
 state_json TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS domain_entities_session ON domain_entities(session_id,kind);
CREATE TABLE IF NOT EXISTS domain_revisions (
 id TEXT PRIMARY KEY, entity_id TEXT NOT NULL REFERENCES domain_entities(id), revision INTEGER NOT NULL,
 event_id TEXT NOT NULL REFERENCES canonical_events(id), state_json TEXT NOT NULL,
 reason TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(entity_id,revision)
);
CREATE TABLE IF NOT EXISTS review_actions (
 id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES canonical_events(id),
 previous_state TEXT NOT NULL, new_state TEXT NOT NULL, correction_json TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS review_actions_event ON review_actions(event_id,created_at);
CREATE TABLE IF NOT EXISTS decision_relationships (
 id TEXT PRIMARY KEY, predecessor_id TEXT NOT NULL REFERENCES domain_entities(id),
 successor_id TEXT NOT NULL REFERENCES domain_entities(id),
 evidence_event_id TEXT NOT NULL REFERENCES canonical_events(id), reason TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(predecessor_id,successor_id), CHECK(predecessor_id<>successor_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS decision_one_successor ON decision_relationships(predecessor_id);
CREATE TABLE IF NOT EXISTS decision_relationship_events (
 id TEXT PRIMARY KEY, relationship_id TEXT NOT NULL REFERENCES decision_relationships(id),
 action TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

class Conflict(ValueError):
    pass


def event_evidence(store, event_id):
    row=store.db.execute('SELECT c.session_id,c.version_id,c.payload_json,s.title,c.active,sel.version_id FROM canonical_events c JOIN sessions s ON s.id=c.session_id LEFT JOIN transcript_selection sel ON sel.session_id=c.session_id WHERE c.id=?',(event_id,)).fetchone()
    if not row: raise LookupError('Source event not found.')
    claim=json.loads(row[2]); lines=store.db.execute('SELECT id,channel,t_start_ms,t_end_ms,text,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id',(row[1],)).fetchall()
    by_id={line[0]:i for i,line in enumerate(lines)}; sources=[]
    for cite in claim.get('citations',[]):
        index=by_id.get(cite.get('line_id'))
        if index is None: continue
        line=lines[index]; start=cite.get('start_char'); end=cite.get('end_char')
        if not isinstance(start,int) or not isinstance(end,int) or not (0<=start<end<=len(line[4])) or line[4][start:end]!=cite.get('quote'): continue
        sources.append({'line_id':line[0], 'channel':line[1], 'start_ms':line[2], 'end_ms':line[3], 'speaker':line[5],
                        'start_char':start,'end_char':end,'quote':cite['quote'],
                        'context':[{'id':x[0],'channel':x[1],'start_ms':x[2],'end_ms':x[3],'text':x[4],'speaker':x[5]} for x in lines[max(0,index-1):index+2]]})
    return {'event_id':event_id,'meeting_id':row[0],'meeting_title':row[3],'version_id':row[1],
            'stale':not row[4] or row[1]!=row[5], 'claim':claim.get('text'), 'citations':sources,
            'citation_valid':bool(sources) and len(sources)==len(claim.get('citations',[]))}


def review(store, session, event_id, action, expected, correction):
    if action not in ('approve', 'reject', 'reopen'):
        raise ValueError('Invalid review action')
    if not isinstance(correction, dict) or set(correction) - {'text', 'kind', 'owner', 'deadline', 'status'}:
        raise ValueError('Invalid correction fields')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        row = store.db.execute('SELECT version_id,payload_json,review_state,active FROM canonical_events WHERE id=? AND session_id=?', (event_id, session)).fetchone()
        selected = store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?', (session,)).fetchone()
        if not row:
            raise LookupError('Candidate not found')
        if not row[3] or not selected or selected[0] != row[0]:
            raise Conflict('Candidate is stale; review the current transcript revision.')
        if row[2] != expected:
            raise Conflict('Review state changed; refresh before retrying.')
        if (action == 'reopen') != (row[2] in ('approved', 'rejected')):
            raise Conflict('Invalid review transition.')
        if action == 'reopen' and store.db.execute("SELECT 1 FROM review_actions WHERE event_id=? AND json_extract(correction_json,'$.linked_entity_id') IS NOT NULL", (event_id,)).fetchone():
            raise Conflict('Reopening a linked revision is not yet supported; create a new corrective revision.')
        claim = json.loads(row[1])
        for key, value in correction.items():
            if value is not None and (not isinstance(value, str) or len(value) > 2000):
                raise ValueError('Invalid correction value')
            claim[key] = value.strip() if isinstance(value, str) else None
        if not claim.get('text') or (action == 'approve' and claim.get('kind') not in ('decision','proposal','action','open_item','next_step','ownership_change','deadline_revision')):
            raise ValueError('A valid event type and text are required.')
        new_state = {'approve':'approved','reject':'rejected','reopen':'unreviewed'}[action]
        # Source payload is immutable; correction is recorded in the review operation and entity revision.
        store.db.execute('UPDATE canonical_events SET review_state=? WHERE id=?', (new_state,event_id))
        store.db.execute('INSERT INTO review_actions(id,event_id,previous_state,new_state,correction_json) VALUES (?,?,?,?,?)',
                         (uuid.uuid4().hex,event_id,row[2],new_state,json.dumps(correction,ensure_ascii=False)))
        existing = store.db.execute('SELECT id,revision,state_json FROM domain_entities WHERE event_id=?', (event_id,)).fetchone()
        if action == 'approve' and existing and claim['kind'] not in ('decision', 'proposal', 'action'):
            raise Conflict('Changing an existing entity type requires a new review workflow.')
        if action == 'approve' and claim['kind'] in ('decision','proposal','action'):
            kind = 'commitment' if claim['kind'] == 'action' else 'decision'
            if existing and json.loads(existing[2])['kind'] != kind:
                raise Conflict('Changing an existing entity type requires a new review workflow.')
            state = {'kind':kind,'text':claim['text'],'owner':claim.get('owner'), 'deadline':claim.get('deadline'),
                     'status':('assigned' if claim.get('owner') else 'unassigned') if kind == 'commitment' else
                              ('confirmed' if claim['kind']=='decision' and claim.get('status')=='accepted' else 'rejected' if claim.get('status')=='rejected' else 'proposed'),
                     'personal_acceptance':'unknown' if kind == 'commitment' else None,
                     'review_state':'approved','citations':claim.get('citations',[])}
            entity_id, rev = (existing[0], existing[1]+1) if existing else (uuid.uuid4().hex,1)
            payload = json.dumps(state,ensure_ascii=False)
            if existing:
                store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?', (payload,rev,entity_id))
            else:
                store.db.execute('INSERT INTO domain_entities(id,kind,event_id,session_id,version_id,state_json,revision) VALUES (?,?,?,?,?,?,?)', (entity_id,kind,event_id,session,row[0],payload,rev))
            store.db.execute('INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason) VALUES (?,?,?,?,?,?)', (uuid.uuid4().hex,entity_id,rev,event_id,payload,'Human review'))
        elif existing:
            state = json.loads(existing[2]); state['review_state'] = new_state
            rev = existing[1] + 1; payload = json.dumps(state,ensure_ascii=False)
            store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?', (payload,rev,existing[0]))
            store.db.execute('INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason) VALUES (?,?,?,?,?,?)', (uuid.uuid4().hex,existing[0],rev,event_id,payload,'Review ' + action))
    return new_state


def entities(store, kind=None, session=None):
    sql = '''SELECT e.id,e.kind,e.session_id,e.version_id,e.event_id,e.state_json,e.revision,e.created_at,e.updated_at,
                    s.title,sel.version_id,ce.active FROM domain_entities e JOIN sessions s ON s.id=e.session_id
                    JOIN canonical_events ce ON ce.id=e.event_id
                    LEFT JOIN transcript_selection sel ON sel.session_id=e.session_id WHERE 1=1'''
    args = []
    if kind:
        sql += ' AND e.kind=?'; args.append(kind)
    if session:
        sql += ' AND e.session_id=?'; args.append(session)
    sql += ' ORDER BY e.updated_at DESC,e.id'
    result=[]
    for row in store.db.execute(sql,args):
        stale_revision=store.db.execute('''SELECT 1 FROM domain_revisions r JOIN canonical_events c ON c.id=r.event_id
            LEFT JOIN transcript_selection s ON s.session_id=c.session_id WHERE r.entity_id=? AND (c.active=0 OR c.version_id IS NOT s.version_id) LIMIT 1''',(row[0],)).fetchone()
        state=json.loads(row[5]); state.update(id=row[0],kind=row[1],session_id=row[2],version_id=row[3],event_id=row[4],revision=row[6],created_at=row[7],updated_at=row[8],meeting_title=row[9],stale=row[3]!=row[10] or not row[11] or bool(stale_revision))
        state['history']=[{'revision':r[0], 'state':json.loads(r[1]), 'reason':r[2], 'created_at':r[3], 'event_id':r[4], 'session_id':r[5], 'version_id':r[6], 'source_kind':r[7]} for r in store.db.execute('SELECT r.revision,r.state_json,r.reason,r.created_at,r.event_id,c.session_id,c.version_id,r.source_kind FROM domain_revisions r JOIN canonical_events c ON c.id=r.event_id WHERE r.entity_id=? ORDER BY r.revision',(row[0],))]
        state['superseded_by'] = store.db.execute("SELECT successor_id FROM decision_relationships WHERE predecessor_id=? AND status='active'",(row[0],)).fetchone()
        state['superseded_by'] = state['superseded_by'][0] if state['superseded_by'] else None
        result.append(state)
    return result


def revise(store, entity_id, expected, changes, reason):
    allowed={'text','owner','deadline','status','personal_acceptance'}
    if not isinstance(changes,dict) or not changes or set(changes)-allowed or not isinstance(reason,str) or not reason.strip() or len(reason)>1000:
        raise ValueError('Valid changes and a reason are required.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        row=store.db.execute('SELECT kind,event_id,state_json,revision FROM domain_entities WHERE id=?',(entity_id,)).fetchone()
        if not row: raise LookupError('Entity not found')
        if row[3]!=expected: raise Conflict('Entity changed; refresh before retrying.')
        state=json.loads(row[2])
        if state['review_state']!='approved': raise Conflict('Entity is not approved.')
        if row[0]=='decision' and set(changes)-{'text','status'}: raise ValueError('Invalid decision fields')
        old_owner=state.get('owner')
        for key,value in changes.items():
            if value is not None and (not isinstance(value,str) or len(value)>2000): raise ValueError('Invalid field value')
            state[key]=value.strip() if isinstance(value,str) else None
        if row[0]=='commitment' and state.get('owner')!=old_owner:
            if 'personal_acceptance' in changes and changes['personal_acceptance']!='unknown': raise ValueError('Record acceptance separately after an owner change.')
            state['personal_acceptance']='unknown'
        statuses={'decision':{'proposed','confirmed','rejected','superseded','reopened'},'commitment':{'proposed','assigned','unassigned','completed','cancelled','rejected'}}
        if not state.get('text') or state['status'] not in statuses[row[0]] or (row[0]=='commitment' and state['personal_acceptance'] not in {'unknown','accepted','rejected'}): raise ValueError('Invalid lifecycle state')
        if row[0]=='decision' and state['status']=='superseded' and not store.db.execute("SELECT 1 FROM decision_relationships WHERE predecessor_id=? AND status='active'",(entity_id,)).fetchone(): raise ValueError('Use a reviewed supersession relationship.')
        if row[0]=='decision' and state['status']!='superseded' and store.db.execute("SELECT 1 FROM decision_relationships WHERE predecessor_id=? AND status='active'",(entity_id,)).fetchone(): raise Conflict('A superseded decision cannot be reopened while its relationship exists.')
        if row[0]=='commitment' and state['status']=='assigned' and not state.get('owner'): raise ValueError('Assigned commitments need an owner.')
        rev=row[3]+1; payload=json.dumps(state,ensure_ascii=False)
        store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(payload,rev,entity_id))
        store.db.execute("INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason,source_kind) VALUES (?,?,?,?,?,?,'manual')",(uuid.uuid4().hex,entity_id,rev,row[1],payload,reason.strip()))
    return rev


def supersede(store, predecessor_id, successor_id, expected_predecessor, expected_successor, reason):
    if predecessor_id == successor_id or not isinstance(reason,str) or not reason.strip() or len(reason)>1000:
        raise ValueError('Distinct decisions and a reason are required.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        records={item['id']:item for item in entities(store,'decision') if item['id'] in (predecessor_id,successor_id)}
        if len(records)!=2: raise LookupError('Decision not found.')
        old,new=records[predecessor_id],records[successor_id]
        if old['revision']!=expected_predecessor or new['revision']!=expected_successor:
            raise Conflict('A decision changed; refresh and retry.')
        if any(x['stale'] or x['review_state']!='approved' or x['status']!='confirmed' for x in (old,new)):
            raise Conflict('Both decisions must be current, reviewed and confirmed.')
        if store.db.execute("SELECT 1 FROM decision_relationships WHERE predecessor_id=? AND status='active'",(predecessor_id,)).fetchone():
            raise Conflict('Decision already has a successor.')
        cursor=successor_id
        while cursor:
            if cursor==predecessor_id: raise Conflict('A decision relationship cannot form a cycle.')
            next_row=store.db.execute("SELECT successor_id FROM decision_relationships WHERE predecessor_id=? AND status='active'",(cursor,)).fetchone()
            cursor=next_row[0] if next_row else None
        evidence=event_evidence(store,new['event_id'])
        if not evidence['citation_valid']: raise Conflict('The successor requires valid source evidence.')
        prior=store.db.execute('SELECT id FROM decision_relationships WHERE predecessor_id=? AND successor_id=?',(predecessor_id,successor_id)).fetchone()
        relationship=prior[0] if prior else uuid.uuid4().hex
        if prior:
            store.db.execute("UPDATE decision_relationships SET status='active',reversed_at=NULL WHERE id=?",(relationship,))
        else:
            store.db.execute('INSERT INTO decision_relationships(id,predecessor_id,successor_id,evidence_event_id,reason) VALUES (?,?,?,?,?)',(relationship,predecessor_id,successor_id,new['event_id'],reason.strip()))
        store.db.execute("INSERT INTO decision_relationship_events(id,relationship_id,action,reason) VALUES (?,?,'confirmed',?)",(uuid.uuid4().hex,relationship,reason.strip()))
        state=json.loads(store.db.execute('SELECT state_json FROM domain_entities WHERE id=?',(predecessor_id,)).fetchone()[0]); state['status']='superseded'
        payload=json.dumps(state,ensure_ascii=False); revision=old['revision']+1
        store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(payload,revision,predecessor_id))
        store.db.execute("INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason,source_kind) VALUES (?,?,?,?,?,?,'reviewed_relationship')",(uuid.uuid4().hex,predecessor_id,revision,new['event_id'],payload,reason.strip()))
    return revision


def reverse_supersession(store, predecessor_id, expected_revision, reason):
    if not isinstance(reason,str) or not reason.strip() or len(reason)>1000: raise ValueError('A reason is required.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        row=store.db.execute("SELECT e.state_json,e.revision,r.id,r.evidence_event_id FROM domain_entities e JOIN decision_relationships r ON r.predecessor_id=e.id WHERE e.id=? AND e.kind='decision' AND r.status='active'",(predecessor_id,)).fetchone()
        if not row: raise LookupError('Active supersession not found.')
        if row[1]!=expected_revision: raise Conflict('Decision changed; refresh and retry.')
        state=json.loads(row[0])
        if state['review_state']!='approved' or state['status']!='superseded': raise Conflict('Decision is not in a reviewable superseded state.')
        state['status']='reopened'; payload=json.dumps(state,ensure_ascii=False); revision=row[1]+1
        store.db.execute("UPDATE decision_relationships SET status='reversed',reversed_at=CURRENT_TIMESTAMP WHERE id=?",(row[2],))
        store.db.execute("INSERT INTO decision_relationship_events(id,relationship_id,action,reason) VALUES (?,?,'reversed',?)",(uuid.uuid4().hex,row[2],reason.strip()))
        store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(payload,revision,predecessor_id))
        store.db.execute("INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason,source_kind) VALUES (?,?,?,?,?,?,'manual_correction')",(uuid.uuid4().hex,predecessor_id,revision,row[3],payload,reason.strip()))
    return revision


def reverse_revision(store, entity_id, expected_revision, target_revision, reason):
    if not isinstance(reason,str) or not reason.strip() or len(reason)>1000: raise ValueError('A reason is required.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        row=store.db.execute('SELECT kind,state_json,revision,event_id FROM domain_entities WHERE id=?',(entity_id,)).fetchone()
        if not row or row[0]!='commitment': raise LookupError('Commitment not found.')
        if row[2]!=expected_revision or target_revision<1 or target_revision>=expected_revision: raise Conflict('Revision changed or target is not historical.')
        target=store.db.execute('SELECT state_json FROM domain_revisions WHERE entity_id=? AND revision=?',(entity_id,target_revision)).fetchone()
        current=json.loads(row[1])
        if not target or current['review_state']!='approved': raise Conflict('Historical state is unavailable or review is not approved.')
        previous=json.loads(target[0]); previous['review_state']='approved'
        # A manual correction does not establish that a participant accepted responsibility.
        if previous.get('owner') != current.get('owner'): previous['personal_acceptance']='unknown'
        payload=json.dumps(previous,ensure_ascii=False); revision=row[2]+1
        store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(payload,revision,entity_id))
        store.db.execute("INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason,source_kind) VALUES (?,?,?,?,?,?,'manual_correction')",(uuid.uuid4().hex,entity_id,revision,row[3],payload,reason.strip()))
    return revision


def audit(store, session):
    row=store.db.execute('SELECT state FROM notes_jobs WHERE session_id=?',(session,)).fetchone()
    if not row: return {'state':'not_analyzed','issues':[]}
    if row[0] == 'unavailable': return {'state':'analysis_unavailable','issues':[]}
    if row[0] != 'ready': return {'state':'analysis_incomplete','issues':[]}
    selected=store.db.execute('SELECT version_id FROM transcript_selection WHERE session_id=?',(session,)).fetchone()
    issues=[]
    for item in entities(store,session=session):
        if item['review_state']!='approved': continue
        def add(category): issues.append({'type':category,'task':item['text'],'entity_id':item['id'],'event_id':item['event_id']})
        if item['stale']: add('stale_evidence')
        if item['kind']=='decision' and item['status'] in ('proposed','reopened'): add('unresolved_proposal')
        if item['kind']=='commitment' and item['status'] not in ('completed','cancelled','rejected'):
            if not item.get('owner'): add('missing_owner')
            if not item.get('deadline'): add('missing_deadline')
            if item.get('owner') and item.get('personal_acceptance')=='unknown': add('acceptance_unknown')
    if selected:
        # Review requirements are per proposed entity, not per transcript sentence.
        from .reconciliation import propose
        events=store.canonical_events(session,selected[0])
        for group in propose(events,selected[0]):
            if group['review_state']=='unreviewed':
                issues.append({'type':'unreviewed_candidate','task':group['text'],'event_id':group['events'][0]['id'],'proposal_id':group['id']})
                if group['kind']=='commitment' and group['status'] not in ('completed','cancelled','rejected'):
                    def proposed_issue(category):
                        issues.append({'type':category,'task':group['text'],'event_id':group['events'][0]['id'],'proposal_id':group['id']})
                    if not group.get('owner'): proposed_issue('missing_owner')
                    if not group.get('deadline'): proposed_issue('missing_deadline')
                    if group.get('owner') and group.get('personal_acceptance')=='unknown': proposed_issue('acceptance_unknown')
                    if group.get('pending_ownership'): proposed_issue('unresolved_ownership_change')
                    if group.get('pending_deadline'): proposed_issue('unresolved_deadline_revision')
                    for conflict in group.get('conflicts',[]): proposed_issue(conflict['type'])
                elif group['kind']=='decision' and group['status']=='proposed':
                    issues.append({'type':'unresolved_proposal','task':group['text'],'event_id':group['events'][0]['id'],'proposal_id':group['id']})
        for event in events:
            review=event.get('human_review_status','unreviewed')
            if event.get('kind')=='open_item' and review in ('approved','unreviewed'):
                issues.append({'type':'open_question' if review=='approved' else 'unreviewed_open_issue',
                               'task':event.get('text',''),'event_id':event['id']})
            elif event.get('kind')=='proposal' and review=='unreviewed':
                issues.append({'type':'unreviewed_proposal','task':event.get('text',''),'event_id':event['id']})
    # An empty extraction has not established completeness.
    count=store.db.execute('SELECT COUNT(*) FROM canonical_events WHERE session_id=? AND version_id=? AND active=1',(session,selected[0] if selected else '')).fetchone()[0]
    if not count: return {'state':'analysis_incomplete','issues':issues}
    operational=[c for c in store.canonical_events(session,selected[0]) if c.get('kind') not in ('context',)] if selected else []
    if not operational: return {'state':'analysis_incomplete','issues':issues}
    return {'state':'review_required' if any(i['type'] in ('unreviewed_candidate','unreviewed_open_issue','unreviewed_proposal') for i in issues) else 'issues_detected' if issues else 'no_detected_issues', 'issues':issues}


def link_revision(store, session, event_id, entity_id, expected_revision, value, reason):
    if not isinstance(value,str) or not value.strip() or len(value)>200 or not isinstance(reason,str) or not reason.strip() or len(reason)>1000:
        raise ValueError('A value and reason are required.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        event=store.db.execute('SELECT c.version_id,c.payload_json,c.review_state,c.active,s.version_id FROM canonical_events c LEFT JOIN transcript_selection s ON s.session_id=c.session_id WHERE c.id=? AND c.session_id=?',(event_id,session)).fetchone()
        if not event: raise LookupError('Candidate not found.')
        if not event[3] or event[0]!=event[4] or event[2]!='unreviewed': raise Conflict('Candidate is stale or already reviewed.')
        claim=json.loads(event[1])
        if claim.get('kind') not in ('ownership_change','deadline_revision'): raise ValueError('Candidate is not a transfer or deadline revision.')
        if not event_evidence(store,event_id)['citation_valid']: raise Conflict('Candidate evidence is invalid or unavailable.')
        if value.strip().casefold() not in ' '.join(c.get('quote','') for c in claim.get('citations',[])).casefold():
            raise ValueError('The new value must appear in the cited source quotation.')
        entity=store.db.execute('''SELECT e.state_json,e.revision,e.event_id,e.version_id,s.version_id,c.active
            FROM domain_entities e LEFT JOIN transcript_selection s ON s.session_id=e.session_id
            JOIN canonical_events c ON c.id=e.event_id WHERE e.id=? AND e.kind='commitment' ''',(entity_id,)).fetchone()
        if not entity: raise LookupError('Commitment not found.')
        state=json.loads(entity[0])
        if entity[1]!=expected_revision or entity[3]!=entity[4] or not entity[5] or state['review_state']!='approved': raise Conflict('Commitment changed or its evidence is stale.')
        if next((item for item in entities(store) if item['id']==entity_id),{}).get('stale',True): raise Conflict('Commitment evidence is stale.')
        field='owner' if claim['kind']=='ownership_change' else 'deadline'
        state[field]=value.strip()
        if field=='owner': state['status']='assigned'; state['personal_acceptance']='unknown'
        rev=entity[1]+1; payload=json.dumps(state,ensure_ascii=False)
        store.db.execute('UPDATE domain_entities SET state_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(payload,rev,entity_id))
        store.db.execute('INSERT INTO domain_revisions(id,entity_id,revision,event_id,state_json,reason) VALUES (?,?,?,?,?,?)',(uuid.uuid4().hex,entity_id,rev,event_id,payload,reason.strip()))
        store.db.execute("UPDATE canonical_events SET review_state='approved' WHERE id=?",(event_id,))
        store.db.execute('INSERT INTO review_actions(id,event_id,previous_state,new_state,correction_json) VALUES (?,?,?,?,?)',(uuid.uuid4().hex,event_id,'unreviewed','approved',json.dumps({'linked_entity_id':entity_id,'field':field,'value':value.strip(),'reason':reason.strip()},ensure_ascii=False)))
    return rev
