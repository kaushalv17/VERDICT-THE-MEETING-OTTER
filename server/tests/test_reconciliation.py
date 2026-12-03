import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts import reconciliation, domain
from receipts.store import FrameStore


def setup_meeting(tmp_path):
    store=FrameStore(tmp_path/'test.db'); session=store.start('Example',True); store.stop(session)
    texts=['Mira, can you prepare the release notes by Tuesday?', 'I accept the responsibility.',
           'Move the release notes deadline from Tuesday to Thursday.', 'I accept the new deadline.',
           'Lee was originally responsible for usability testing.', 'I suggest transferring that responsibility to Sam.',
           'Sam will now handle usability testing.', 'Morgan will prepare the release checklist.']
    lines=[{'channel':0,'start_ms':i*100,'end_ms':i*100+90,'text':text} for i,text in enumerate(texts)]
    version=store.create_version(session,'manual',lines)
    ids=[r[0] for r in store.db.execute('SELECT id FROM revision_lines WHERE version_id=? ORDER BY t_start_ms',(version,))]
    types=['request','acceptance','deadline_revision','deadline_acceptance','historical_ownership','ownership_proposal','ownership_confirmation','assignment']
    refs=['prepare release notes']*4+['usability testing']*3+['prepare release checklist']
    owners=['Mira',None,None,None,None,'Sam','Sam','Morgan']
    previous=[None,None,None,None,'Lee',None,None,None]
    deadlines=['Tuesday',None,'Thursday',None,None,None,None,None]
    claims=[]
    for i,text in enumerate(texts):
        claims.append({'kind':'action' if types[i] in ('request','assignment') else types[i], 'event_type':types[i], 'task_reference':refs[i], 'text':text,
          'owner':owners[i],'previous_owner':previous[i],'deadline':deadlines[i], 'status':'unknown', 'event':{},
          'citations':[{'line_id':ids[i],'revision':1,'start_char':0,'end_char':len(text),'quote':text}], 'citation_valid':True})
    with store.db: store.save_canonical_events(session,version,claims)
    return store,session,version,claims


def test_ordered_lifecycles_and_similar_but_distinct_tasks(tmp_path):
    store,session,version,claims=setup_meeting(tmp_path)
    groups=reconciliation.propose(claims,version)
    assert len(groups)==3
    release,testing,checklist=groups
    assert len(release['events'])==4 and release['owner']=='Mira' and release['deadline']=='Thursday'
    assert [x['value'] for x in release['deadline_history']]==['Tuesday','Thursday']
    assert testing['owner']=='Sam' and testing['owner_history'][0]['value']=='Lee' and testing['deadline'] is None
    assert release['personal_acceptance']=='unknown' and checklist['text']=='prepare release checklist'
    assert all('require human review' in g['uncertainties'][0] for g in groups)
    store.close()


def test_unrelated_unanchored_events_do_not_become_tasks():
    claims=[{'id':str(i),'kind':'acceptance','event_type':'acceptance','text':'I agree','citations':[{'quote':'I agree'}]} for i in range(2)]
    assert reconciliation.propose(claims,'v')==[]


def test_group_review_is_transactional_revision_scoped_and_not_repeatable(tmp_path):
    store,session,version,claims=setup_meeting(tmp_path)
    group=reconciliation.propose(claims,version)[0]
    selected=[claims[i]['id'] for i in [0,1,2,3]]
    state={'kind':'commitment','text':'Prepare release notes','owner':'Mira','deadline':'Thursday','status':'assigned'}
    with pytest.raises(ValueError,match='owner'):
        reconciliation.review_group(store,session,version,group['id'],selected,[],{**state,'owner':'Unmentioned'})
    assert store.db.execute('SELECT COUNT(*) FROM domain_entities').fetchone()[0]==0
    assert store.db.execute("SELECT COUNT(*) FROM review_actions").fetchone()[0]==0
    entity=reconciliation.review_group(store,session,version,group['id'],selected,[],state)
    record=next(e for e in domain.entities(store) if e['id']==entity)
    assert record['owner']=='Mira' and record['deadline']=='Thursday' and record['personal_acceptance']=='unknown'
    assert len(record['history'])==4
    with pytest.raises(domain.Conflict): reconciliation.review_group(store,session,version,group['id'],selected,[],state)
    store.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':50,'text':'changed'}])
    with pytest.raises(domain.Conflict,match='revision'): reconciliation.review_group(store,session,version,group['id'],selected,[],state)
    store.close()


def test_partial_rejection_and_duplicate_promotion_guard(tmp_path):
    store,session,version,claims=setup_meeting(tmp_path)
    group=reconciliation.propose(claims,version)[0]
    state={'kind':'commitment','text':'Prepare release notes','owner':'Mira','deadline':'Tuesday','status':'assigned'}
    reconciliation.review_group(store,session,version,group['id'],[claims[0]['id']],[claims[1]['id']],state)
    assert store.db.execute('SELECT review_state FROM canonical_events WHERE id=?',(claims[1]['id'],)).fetchone()[0]=='rejected'
    with pytest.raises(domain.Conflict): reconciliation.review_group(store,session,version,group['id'],[claims[2]['id']],[],{**state,'deadline':'Thursday'})
    assert store.db.execute('SELECT COUNT(*) FROM domain_entities').fetchone()[0]==1
    store.close()


def test_reject_only_group_is_audited_and_repeat_conflicts(tmp_path):
    store,session,version,claims=setup_meeting(tmp_path)
    group=reconciliation.propose(claims,version)[0]
    assert reconciliation.reject_group(store,session,version,group['id'],[claims[1]['id']])==1
    assert store.db.execute('SELECT COUNT(*) FROM domain_entities').fetchone()[0]==0
    with pytest.raises(domain.Conflict): reconciliation.reject_group(store,session,version,group['id'],[claims[1]['id']])
    store.close()


def test_transfer_proposal_does_not_change_current_owner(tmp_path):
    store,session,version,claims=setup_meeting(tmp_path)
    claims[6]['event_type']='rejection'
    groups=reconciliation.propose(claims,version)
    assert not any(g['text']=='usability testing' for g in groups)
    store.close()

def test_machine_reference_is_identity_not_display_and_normalizes_separator():
    claims = [
        {'id':'a','kind':'action','event_type':'request','text':'Prepare the release notes.','task_reference':'release_notes','owner':'Mira','deadline':'Tuesday','citations':[{'quote':'Mira, prepare the release notes.'}]},
        {'id':'b','kind':'action','event_type':'assignment','text':'Prepare the release notes.','task_reference':'release notes','owner':None,'deadline':None,'citations':[{'quote':'Prepare the release notes.'}]},
    ]
    groups = reconciliation.propose(claims,'v')
    assert len(groups)==1 and len(groups[0]['events'])==2
    assert groups[0]['text']=='Prepare the release notes.'
    assert groups[0]['task_reference']=='release_notes'

def test_reducer_pending_changes_and_rejection():
    def ev(i,kind,quote,**values):
        return {'id':str(i),'event_type':kind,'citations':[{'quote':quote}],**values}
    request=ev(1,'request','Mira, prepare the plan by Tuesday.',owner='Mira',deadline='by Tuesday')
    proposed=ev(2,'ownership_proposal','I suggest transferring that responsibility to Sam.',owner='Sam')
    rejected=ev(3,'rejection','No, keep the current owner.')
    revision=ev(4,'deadline_revision','We should move the deadline from Tuesday to Thursday.',deadline='Thursday')
    pending=reconciliation.reduce_lifecycle([request,proposed,rejected,revision])
    assert pending['owner']=='Mira' and pending['deadline']=='Tuesday'
    assert pending['pending_ownership'] is None and pending['pending_deadline']['value']=='Thursday'
    final=reconciliation.reduce_lifecycle([request,proposed,rejected,revision,ev(5,'deadline_acceptance','I accept the new deadline.')])
    assert final['deadline']=='Thursday' and final['original_deadline']=='Tuesday'
    assert final['personal_acceptance']=='unknown' and final['acceptance_evidence']==['5']
    assert final['field_support']['deadline']['event_ids']==['4','5']


def test_group_link_is_revision_guarded_transactional_and_not_repeatable(tmp_path):
    store,session,version,claims=setup_meeting(tmp_path)
    group=reconciliation.propose(claims,version)[0]
    state={'kind':'commitment','text':'Prepare release notes','owner':'Mira','deadline':'Tuesday','status':'assigned'}
    entity=reconciliation.review_group(store,session,version,group['id'],[claims[0]['id']],[],state)
    group=reconciliation.propose(store.canonical_events(session,version),version)[0]
    with pytest.raises(ValueError):
        reconciliation.link_group(store,session,version,group['id'],entity,1,[claims[2]['id']],{'deadline':'Unmentioned'})
    assert store.db.execute('SELECT revision FROM domain_entities WHERE id=?',(entity,)).fetchone()[0]==1
    assert reconciliation.link_group(store,session,version,group['id'],entity,1,[claims[2]['id']],{'deadline':'Thursday'})==2
    with pytest.raises(domain.Conflict): reconciliation.link_group(store,session,version,group['id'],entity,1,[claims[2]['id']],{'deadline':'Thursday'})
    store.close()

def test_distinct_actions_sharing_same_reference_remain_separate():
    def ev(i,text): return {'id':str(i),'kind':'action','event_type':'assignment','text':text,'task_reference':'service_api','citations':[{'quote':text}]}
    groups=reconciliation.propose([ev(1,'Implement the service API.'),ev(2,'Test the service API.'),ev(3,'Deploy the service API.')],'v')
    assert len(groups)==3

def test_reducer_rejected_deadline_and_conflicting_owner():
    def ev(i,kind,quote,**values): return {'id':str(i),'event_type':kind,'citations':[{'quote':quote}],**values}
    events=[ev(1,'assignment','Mira will prepare the plan by Tuesday.',owner='Mira',deadline='Tuesday'),
            ev(2,'deadline_revision','We suggest moving the deadline from Tuesday to Thursday.',deadline='Thursday'),
            ev(3,'rejection','No, keep Tuesday.'),ev(4,'assignment','Sam will prepare the plan.',owner='Sam')]
    state=reconciliation.reduce_lifecycle(events)
    assert state['deadline']=='Tuesday' and state['pending_deadline'] is None
    assert state['owner']=='Mira' and state['conflicts'][0]['type']=='conflicting_assignments'


def test_revision_can_preserve_explicit_old_date_without_initial_assignment():
    events=[{'id':'1','event_type':'deadline_revision','deadline':'Friday','citations':[{'quote':'Move the deadline from Monday to Friday.'}]}]
    state=reconciliation.reduce_lifecycle(events)
    assert state['original_deadline']=='Monday'
    assert [x['value'] for x in state['deadline_history']]==['Monday','Friday']


def test_different_lifecycle_references_link_to_concrete_task_and_history():
    def event(i, kind, text, ref, **fields):
        return {'id':str(i),'kind':'action' if kind in ('request','assignment') else kind,
                'event_type':kind,'text':text,'task_reference':ref,'citations':[{'quote':text}],**fields}
    claims=[event(1,'request','Mira, can you complete the service API by Tuesday?','service_api_completion',owner='Mira',deadline='Tuesday'),
            event(2,'deadline_revision','We need to move the service API deadline from Tuesday to Thursday.','service_api_deadline',deadline='Thursday'),
            event(3,'deadline_acceptance','I accept the new deadline and will deliver the service API by Thursday.','service_api_new_deadline'),
            event(4,'historical_ownership','Lee was originally responsible for usability testing.',None,previous_owner='Lee'),
            event(5,'ownership_proposal','I suggest transferring that responsibility to Sam.','usability_testing_responsibility'),
            event(6,'ownership_confirmation','Sam will now handle usability testing.','usability_testing_responsibility',owner='Sam')]
    first,second=reconciliation.propose(claims,'v')
    assert first['text']=='Complete the service API.'
    assert first['deadline']=='Thursday' and first['original_deadline']=='Tuesday'
    assert [x['value'] for x in first['deadline_history']]==['Tuesday','Thursday']
    assert first['field_support']['deadline']['event_ids']==['2','3']
    assert first['personal_acceptance']=='unknown'
    assert second['text']=='Perform usability testing.'
    assert [x['value'] for x in second['owner_history']]==['Lee','Sam']
    assert len(second['events'])==3


def test_lifecycle_link_remains_unresolved_when_task_is_ambiguous():
    def event(i,kind,text,ref,**fields):
        return {'id':str(i),'kind':'action' if kind=='assignment' else kind,'event_type':kind,'text':text,'task_reference':ref,'citations':[{'quote':text}],**fields}
    claims=[event(1,'assignment','Mira will implement the service API.','service_api',owner='Mira'),
            event(2,'assignment','Sam will test the service API.','service_api',owner='Sam'),
            event(3,'deadline_revision','Move the service API deadline from Tuesday to Thursday.','service_api_deadline',deadline='Thursday')]
    groups=reconciliation.propose(claims,'v')
    assert len(groups)==2 and all(g['deadline'] is None for g in groups)
