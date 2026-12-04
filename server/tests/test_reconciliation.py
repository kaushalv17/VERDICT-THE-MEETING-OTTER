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


@pytest.mark.parametrize('quote', [
    'If the release is approved, Mira will prepare the plan by Tuesday.',
    'We did not assign Mira to prepare the plan.',
    '“Mira will prepare the plan by Tuesday.”',
])
def test_non_assertions_do_not_create_assignment_fields(quote):
    event={'id':'conditional','event_type':'assignment','owner':'Mira','deadline':'Tuesday','citations':[{'quote':quote}]}
    state=reconciliation.reduce_lifecycle([event])
    assert state['owner'] is None and state['deadline'] is None
    assert state['transitions'][0]['state']=='unresolved_non_assertion'
    assert state['personal_acceptance']=='unknown'


def test_hypothetical_decision_stays_proposed():
    claim={'id':'d','kind':'decision','event_type':'decision','status':'accepted',
           'text':'Adopt the database','citations':[{'quote':'If testing succeeds, we will adopt the database.'}]}
    assert reconciliation.propose([claim], 'v')[0]['status']=='proposed'


def test_completion_then_reopening_remains_a_reviewable_suggestion():
    def event(i,kind,quote,**fields):
        return {'id':str(i),'event_type':kind,'kind':'action' if kind=='assignment' else kind,
                'text':quote,'task_reference':'inventory audit','citations':[{'quote':quote}],**fields}
    claims=[event(1,'assignment','Mina will audit inventory.',owner='Mina'),
            event(2,'completion','The inventory audit is complete.'),
            event(3,'reopening','Reopen the inventory audit.')]
    proposal=reconciliation.propose(claims,'revision')[0]
    assert proposal['status']=='assigned' and proposal['personal_acceptance']=='unknown'
    assert proposal['transitions'][-1]['state']=='reopened_review_required'
    assert proposal['review_state']=='unreviewed'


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
    assert len(groups)==3 and all(g['deadline'] is None for g in groups)
    assert groups[2]['unresolved_relationship'] and [e['id'] for e in groups[2]['events']]==['3']


def test_conflicting_deadline_acceptance_does_not_confirm_pending_change():
    def e(i,kind,quote,**fields):
        return {'id':str(i),'event_type':kind,'citations':[{'quote':quote}],**fields}
    state=reconciliation.reduce_lifecycle([
        e(1,'assignment','Mira will prepare the report by Tuesday.',owner='Mira',deadline='Tuesday'),
        e(2,'deadline_revision','We suggest moving the deadline from Tuesday to Thursday.',deadline='Thursday'),
        e(3,'deadline_acceptance','I accept the new deadline and will deliver by Friday.')])
    assert state['deadline']=='Tuesday' and state['pending_deadline']['value']=='Thursday'
    assert state['conflicts'][0]['type']=='conflicting_deadline_acceptance'
    assert state['personal_acceptance']=='unknown'


def test_competing_pending_changes_are_not_silently_overwritten():
    def e(i,kind,quote,**fields): return {'id':str(i),'event_type':kind,'citations':[{'quote':quote}],**fields}
    state=reconciliation.reduce_lifecycle([e(1,'assignment','Prepare it by Tuesday.',deadline='Tuesday'),
        e(2,'deadline_revision','Suggest moving from Tuesday to Thursday.',deadline='Thursday'),
        e(3,'deadline_revision','Suggest moving from Tuesday to Friday.',deadline='Friday'),
        e(4,'ownership_proposal','Suggest transfer to Lee.',owner='Lee'),
        e(5,'ownership_proposal','Suggest transfer to Sam.',owner='Sam')])
    assert state['pending_deadline']['value']=='Thursday' and state['pending_ownership']['value']=='Lee'
    assert {c['type'] for c in state['conflicts']}=={'conflicting_deadline_proposals','conflicting_ownership_proposals'}


def test_unidentified_acceptance_links_only_to_one_matching_pending_deadline():
    def e(i,kind,quote,ref,**fields): return {'id':str(i),'kind':'action' if kind=='assignment' else kind,'event_type':kind,'text':quote,'task_reference':ref,'citations':[{'quote':quote}],**fields}
    claims=[e(1,'assignment','Prepare the release notes by Tuesday.','release_notes',deadline='Tuesday'),
            e(2,'deadline_revision','Suggest moving the release notes from Tuesday to Thursday.','release_notes_deadline',deadline='Thursday'),
            e(3,'deadline_acceptance','I accept the new deadline and will deliver by Thursday.',None)]
    group=reconciliation.propose(claims,'v')[0]
    assert group['deadline']=='Thursday' and len(group['events'])==3
    assert group['personal_acceptance']=='unknown'


def test_deadline_acceptance_with_other_object_does_not_link_by_date_alone():
    def e(i,kind,text,ref,**kw):
        return {'id':str(i),'kind':'action' if kind=='assignment' else kind,'event_type':kind,'text':text,'task_reference':ref,'citations':[{'quote':text}],**kw}
    claims=[e(1,'assignment','Prepare the release notes by Tuesday.','release_notes',deadline='Tuesday'),
            e(2,'deadline_revision','Suggest moving the release notes from Tuesday to Thursday.','release_notes_deadline',deadline='Thursday'),
            e(3,'deadline_acceptance','I accept the new deadline for design review by Thursday.','design_review_deadline')]
    group=reconciliation.propose(claims,'v')[0]
    assert len(group['events'])==2 and group['deadline']=='Tuesday'
    assert group['pending_deadline']['value']=='Thursday'


def test_anaphoric_acceptance_does_not_jump_over_another_task():
    def e(i,kind,text,ref,**kw):
        return {'id':str(i),'kind':'action' if kind=='assignment' else kind,'event_type':kind,'text':text,'task_reference':ref,'citations':[{'quote':text}],**kw}
    claims=[e(1,'assignment','Prepare release notes by Tuesday.','release_notes',deadline='Tuesday'),
            e(2,'deadline_revision','Suggest moving release notes from Tuesday to Thursday.','release_notes_deadline',deadline='Thursday'),
            e(3,'assignment','Test the service API.','service_api_testing'),
            e(4,'deadline_acceptance','I accept the new deadline by Thursday.',None)]
    groups=reconciliation.propose(claims,'v')
    assert groups[0]['deadline']=='Tuesday' and groups[0]['pending_deadline']['value']=='Thursday'
    assert all(e['id']!='4' for g in groups[:2] for e in g['events'])
    assert groups[-1]['unresolved_relationship'] and groups[-1]['events'][0]['id']=='4'


def test_multiword_deadline_acceptance_does_not_truncate_or_guess():
    def e(i,kind,text,**kw): return {'id':str(i),'event_type':kind,'citations':[{'quote':text}],**kw}
    proposed=[e(1,'assignment','The plan is due Tuesday.',deadline='Tuesday'),
              e(2,'deadline_revision','Suggest moving the date to next Monday.',deadline='next Monday')]
    accepted=reconciliation.reduce_lifecycle(proposed+[e(3,'deadline_acceptance','I accept the new date and will deliver by next Monday.')])
    assert accepted['deadline']=='next Monday'
    uncertain=reconciliation.reduce_lifecycle(proposed+[e(3,'deadline_acceptance','I accept the new date and will deliver by next Friday.')])
    assert uncertain['deadline']=='Tuesday' and uncertain['pending_deadline']['value']=='next Monday'
    assert uncertain['conflicts'][0]['type']=='ambiguous_deadline_acceptance'


def test_deadline_revision_target_must_match_the_explicit_from_to_relation():
    events=[{'id':'1','event_type':'assignment','deadline':'Tuesday','citations':[{'quote':'The plan is due Tuesday.'}]},
            {'id':'2','event_type':'deadline_revision','deadline':'Friday','citations':[{'quote':'Move the date from Tuesday to Thursday; Friday is another milestone.'}]}]
    state=reconciliation.reduce_lifecycle(events)
    assert state['deadline']=='Tuesday' and state['pending_deadline'] is None
    assert state['conflicts'][0]['type']=='deadline_revision_target_mismatch'

@pytest.mark.parametrize(('quote','owner_pending','deadline_pending'), [
    ('Reject the ownership transfer.', False, True),
    ('Reject the proposed deadline.', True, False),
    ('No, not that.', True, True),
])
def test_explicit_rejection_disambiguates_simultaneous_pending_changes(quote, owner_pending, deadline_pending):
    def ev(i, kind, source, **values):
        return {'id':str(i), 'event_type':kind, 'citations':[{'quote':source}], **values}
    events=[ev(1,'assignment','Mira will prepare the plan by Tuesday.',owner='Mira',deadline='Tuesday'),
            ev(2,'ownership_proposal','Suggest transfer to Sam.',owner='Sam'),
            ev(3,'deadline_revision','Suggest moving Tuesday to Thursday.',deadline='Thursday'),
            ev(4,'rejection',quote)]
    state=reconciliation.reduce_lifecycle(events)
    assert bool(state['pending_ownership']) is owner_pending
    assert bool(state['pending_deadline']) is deadline_pending
    assert state['owner']=='Mira' and state['deadline']=='Tuesday'
    assert state['personal_acceptance']=='unknown'


def test_multiword_deadline_history_remains_literal_and_field_evidence_is_exact():
    event={'id':'r','event_type':'deadline_revision','deadline':'April 5, 2026','citations':[{'line_id':'line','start_char':10,'end_char':73,'quote':'Suggest moving from March 3, 2026 to April 5, 2026.'}]}
    state=reconciliation.reduce_lifecycle([event])
    assert state['deadline']=='March 3, 2026'
    assert state['pending_deadline']['value']=='April 5, 2026'
    source=state['field_support']['deadline']['literal_citations'][0]
    assert source['quote']=='March 3, 2026' and source['start_char']==10+event['citations'][0]['quote'].index('March')


def test_disagreement_cannot_confirm_a_proposed_deadline():
    def ev(id,kind,quote,**kwargs): return {'id':id,'event_type':kind,'citations':[{'quote':quote}],**kwargs}
    items=[ev('a','assignment','Complete the review by Friday.',deadline='Friday'),
           ev('b','deadline_revision','Suggest moving from Friday to next Monday.',deadline='next Monday'),
           ev('c','deadline_acceptance','I do not agree to next Monday.')]
    result=reconciliation.reduce_lifecycle(items)
    assert result['deadline']=='Friday' and result['pending_deadline']['value']=='next Monday'
    assert result['transitions'][-1]['state']=='unresolved_non_assertion'


def test_similarly_named_assignments_with_distinct_owners_are_not_merged():
    def e(id,owner): return {'id':id,'kind':'action','event_type':'assignment','task_reference':'release checklist','text':'Prepare release checklist','owner':owner,'citations':[{'quote':owner+' will prepare release checklist.'}]}
    groups=reconciliation.propose([e('a','Lena'),e('b','Omar')],'v')
    assert len(groups)==2 and {g['owner'] for g in groups}=={'Lena','Omar'}


def test_unlinked_revision_remains_visible_as_uncertain_relationship():
    event={'id':'r','kind':'action','event_type':'deadline_revision','text':'Revise inspection deadline','task_reference':'inspection review','deadline':'Monday','citations':[{'quote':'Suggest moving the inspection review deadline to Monday.'}]}
    groups=reconciliation.propose([event],'v')
    assert len(groups)==1 and groups[0]['events'][0]['id']=='r'
    assert any('unresolved' in x for x in groups[0]['uncertainties'])
