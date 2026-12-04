import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts import domain


def setup_store(tmp_path):
    store = FrameStore(tmp_path / 'test.db')
    session = store.start('Meeting', True)
    store.stop(session)
    version = store.create_version(session, 'manual', [{'channel': 0, 'start_ms': 0, 'end_ms': 1000, 'text': 'Rahul will do this by Friday.'}])
    line = store.db.execute('SELECT id FROM revision_lines WHERE version_id=?', (version,)).fetchone()[0]
    claim = {'kind':'action','text':'Complete this task','status':'assigned','owner':'Rahul','deadline':'Friday','citations':[{'line_id':line,'start_char':0,'end_char':29,'quote':'Rahul will do this by Friday.'}]}
    with store.db: store.save_canonical_events(session, version, [claim])
    return store, session, version, claim['id']


def test_review_lifecycle_history_and_stale_evidence(tmp_path):
    store, session, version, event = setup_store(tmp_path)
    assert domain.review(store, session, event, 'approve', 'unreviewed', {}) == 'approved'
    item = domain.entities(store)[0]
    assert item['owner'] == 'Rahul' and item['personal_acceptance'] == 'unknown'
    domain.revise(store, item['id'], 1, {'owner':'Aman','deadline':'Monday'}, 'Manual correction')
    item = domain.entities(store)[0]
    assert item['owner'] == 'Aman' and item['history'][0]['state']['owner'] == 'Rahul'
    assert item['history'][0]['state']['deadline'] == 'Friday'
    with pytest.raises(domain.Conflict): domain.revise(store, item['id'], 1, {'owner':'Someone'}, 'stale')
    with pytest.raises(domain.Conflict): domain.review(store, session, event, 'approve', 'unreviewed', {})
    store.create_version(session, 'manual', [{'channel':0,'start_ms':0,'end_ms':1000,'text':'Changed transcript'}])
    assert domain.entities(store)[0]['stale'] is True
    with pytest.raises(domain.Conflict): domain.review(store, session, event, 'reopen', 'approved', {})
    store.close()
    reopened = FrameStore(tmp_path / 'test.db')
    assert len(domain.entities(reopened)[0]['history']) == 2
    reopened.close()


def test_review_rejection_reopening_and_atomic_failure(tmp_path):
    store, session, _, event = setup_store(tmp_path)
    with pytest.raises(ValueError): domain.review(store,session,event,'approve','unreviewed',{'kind':'invalid'})
    assert store.db.execute('SELECT review_state FROM canonical_events WHERE id=?',(event,)).fetchone()[0] == 'unreviewed'
    domain.review(store,session,event,'reject','unreviewed',{})
    assert not domain.entities(store)
    domain.review(store,session,event,'reopen','rejected',{})
    domain.review(store,session,event,'approve','unreviewed',{'owner':None})
    assert domain.entities(store)[0]['status'] == 'unassigned'
    store.close()


def test_closure_requires_analysis_and_reports_reviewed_missing_fields(tmp_path):
    store, session, _, event = setup_store(tmp_path)
    assert domain.audit(store,session)['state']=='not_analyzed'
    with store.db: store.db.execute("INSERT INTO notes_jobs VALUES (?, 'ready', '[]', NULL)",(session,))
    assert domain.audit(store,session)['state']=='review_required'
    domain.review(store,session,event,'approve','unreviewed',{'owner':None,'deadline':None})
    audit=domain.audit(store,session)
    assert audit['state']=='issues_detected'
    assert {i['type'] for i in audit['issues']} == {'missing_owner','missing_deadline'}
    store.close()


def test_changed_extraction_never_inherits_review(tmp_path):
    store, session, version, event = setup_store(tmp_path)
    domain.review(store,session,event,'approve','unreviewed',{})
    old=store.canonical_events(session,version)[0]
    changed={k:v for k,v in old.items() if k not in ('id','human_review_status')}
    changed['owner']='Aman'
    with store.db: store.save_canonical_events(session,version,[changed])
    assert changed['id'] != event
    assert store.canonical_events(session,version)[0]['human_review_status']=='unreviewed'
    assert domain.entities(store)[0]['stale']
    store.close()


def test_explicit_transfer_links_source_and_prevents_duplicate_or_stale_review(tmp_path):
    store, session, version, event = setup_store(tmp_path)
    domain.review(store,session,event,'approve','unreviewed',{})
    item=domain.entities(store)[0]
    other=store.start('Follow up',True); store.stop(other)
    new_version=store.create_version(other,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':'Aman takes over this task.'}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(new_version,)).fetchone()[0]
    transfer={'kind':'ownership_change','text':'This task','status':'review_required','citations':[{'line_id':line,'start_char':0,'end_char':26,'quote':'Aman takes over this task.'}]}
    with store.db: store.save_canonical_events(other,new_version,[transfer])
    with pytest.raises(ValueError): domain.link_revision(store,other,transfer['id'],item['id'],1,'Unmentioned','Reviewed source')
    assert domain.link_revision(store,other,transfer['id'],item['id'],1,'Aman','Same task confirmed by reviewer')==2
    updated=domain.entities(store)[0]
    assert updated['owner']=='Aman' and updated['personal_acceptance']=='unknown'
    assert updated['history'][1]['event_id']==transfer['id'] and updated['history'][1]['session_id']==other
    from receipts import search
    assert any(x['kind']=='commitment' and x['source_id']==item['id'] for x in search.search(store,'task'))
    with store.db: store.db.execute('UPDATE sessions SET archived=1 WHERE id=?',(other,))
    assert not any(x['kind']=='commitment' and x['source_id']==item['id'] for x in search.search(store,'task'))
    with store.db: store.db.execute('UPDATE sessions SET archived=0 WHERE id=?',(other,))
    with pytest.raises(domain.Conflict): domain.link_revision(store,other,transfer['id'],item['id'],1,'Aman','Again')
    with pytest.raises(domain.Conflict): domain.review(store,other,transfer['id'],'reopen','approved',{})
    from receipts.sharing import make_snapshot
    assert make_snapshot(store,session,version)['records']==[]  # no cross-meeting changes in a scoped snapshot
    store.create_version(other,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':'Corrected follow-up'}])
    assert domain.entities(store)[0]['stale']
    store.close()


def decision(store, title, text):
    session=store.start(title,True); store.stop(session)
    version=store.create_version(session,'manual',[{'channel':0,'start_ms':100,'end_ms':700,'text':text}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    claim={'kind':'decision','status':'accepted','text':text,'citations':[{'line_id':line,'start_char':0,'end_char':len(text),'quote':text}]}
    with store.db: store.save_canonical_events(session,version,[claim])
    domain.review(store,session,claim['id'],'approve','unreviewed',{})
    return session,version,claim['id']


def test_reviewed_decision_supersession_and_immutable_source(tmp_path):
    store=FrameStore(tmp_path/'decisions.db')
    session,version,first_event=decision(store,'First','We choose MongoDB.')
    other,new_version,new_event=decision(store,'Second','We replace MongoDB with PostgreSQL.')
    old=next(x for x in domain.entities(store) if x['event_id']==first_event)
    new=next(x for x in domain.entities(store) if x['event_id']==new_event)
    assert domain.supersede(store,old['id'],new['id'],1,1,'Explicit replacement reviewed')==2
    old=next(x for x in domain.entities(store) if x['id']==old['id'])
    assert old['status']=='superseded' and old['superseded_by']==new['id']
    assert old['history'][1]['event_id']==new_event
    evidence=domain.event_evidence(store,new_event)
    assert evidence['meeting_id']==other and evidence['version_id']==new_version
    assert evidence['citations'][0]['quote']=='We replace MongoDB with PostgreSQL.'
    assert evidence['citation_valid']
    with pytest.raises(domain.Conflict): domain.supersede(store,old['id'],new['id'],1,1,'Duplicate')
    with pytest.raises(domain.Conflict): domain.revise(store,old['id'],2,{'status':'confirmed'},'Incorrect reopening')
    store.create_version(other,'manual',[{'channel':0,'start_ms':0,'end_ms':1,'text':'Corrected'}])
    assert next(x for x in domain.entities(store) if x['id']==old['id'])['stale']
    assert domain.event_evidence(store,new_event)['citations'][0]['quote']=='We replace MongoDB with PostgreSQL.'
    store.close()


def test_cross_meeting_supersession_retrieval_distinguishes_replaced_record(tmp_path):
    from receipts import history, answering
    store=FrameStore(tmp_path/'memory.db')
    first,_,old_event=decision(store,'Planning','We choose weekly sensor review.')
    second,_,new_event=decision(store,'Follow up','We replace weekly sensor review with daily sensor review.')
    records=domain.entities(store)
    old=next(x for x in records if x['event_id']==old_event)
    new=next(x for x in records if x['event_id']==new_event)
    domain.supersede(store,old['id'],new['id'],1,1,'Reviewed replacement')
    result=history.retrieve(store,'Which sensor review decision was superseded?')
    materials=answering.source_material(store,result['results'])
    assert any('Superseded reviewed decision' in x['text'] for x in materials)
    assert any('Current reviewed record' in x['text'] for x in materials)
    with store.db: store.db.execute('UPDATE sessions SET archived=1 WHERE id=?',(second,))
    result=history.retrieve(store,'Which sensor review decision was superseded?')
    assert all(x.get('session_id')!=second for x in result['results'])
    assert all(x.get('source_event_id')!=new_event for x in result['results'])
    store.close()


def test_manual_correction_restores_prior_state_without_erasing_history(tmp_path):
    store,session,_,event=setup_store(tmp_path)
    domain.review(store,session,event,'approve','unreviewed',{})
    item=domain.entities(store)[0]
    domain.revise(store,item['id'],1,{'owner':'Aman'},'Correction')
    assert domain.reverse_revision(store,item['id'],2,1,'Wrong owner')==3
    item=domain.entities(store)[0]
    assert item['owner']=='Rahul' and item['personal_acceptance']=='unknown'
    assert item['history'][1]['state']['owner']=='Aman'
    assert item['history'][2]['source_kind']=='manual_correction'
    with pytest.raises(domain.Conflict): domain.reverse_revision(store,item['id'],2,1,'Repeated')
    store.close()


def test_owner_transfer_resets_previous_personal_acceptance(tmp_path):
    store, session, _, event = setup_store(tmp_path)
    domain.review(store,session,event,'approve','unreviewed',{})
    item=domain.entities(store)[0]
    domain.revise(store,item['id'],1,{'personal_acceptance':'accepted'},'Recorded participant confirmation')
    domain.revise(store,item['id'],2,{'owner':'Aman'},'Ownership changed')
    assert domain.entities(store)[0]['personal_acceptance']=='unknown'
    with pytest.raises(ValueError): domain.revise(store,item['id'],3,{'owner':'Maya','personal_acceptance':'accepted'},'Cannot infer new acceptance')
    assert domain.entities(store)[0]['owner']=='Aman'
    store.close()


def test_supersession_reversal_preserves_audit_and_reopens(tmp_path):
    store=FrameStore(tmp_path/'decisions.db')
    _,_,old_event=decision(store,'First','We choose MongoDB.')
    _,_,new_event=decision(store,'Second','We replace MongoDB with PostgreSQL.')
    old=next(x for x in domain.entities(store) if x['event_id']==old_event)
    new=next(x for x in domain.entities(store) if x['event_id']==new_event)
    domain.supersede(store,old['id'],new['id'],1,1,'Confirmed by reviewer')
    with pytest.raises(domain.Conflict):domain.reverse_supersession(store,old['id'],1,'stale')
    assert domain.reverse_supersession(store,old['id'],2,'Incorrect relationship')==3
    item=next(x for x in domain.entities(store) if x['id']==old['id'])
    assert item['status']=='reopened' and item['superseded_by'] is None
    assert item['history'][1]['state']['status']=='superseded'
    assert item['history'][2]['source_kind']=='manual_correction'
    assert store.db.execute('SELECT action FROM decision_relationship_events ORDER BY rowid').fetchall()==[('confirmed',),('reversed',)]
    store.close()


def test_closure_surfaces_unreviewed_open_items_without_turning_context_into_findings(tmp_path):
    store=FrameStore(tmp_path/'issues.db');session=store.start('Synthetic meeting',True);store.stop(session)
    texts=['We are discussing the release.','Is the release date known?','We could postpone the launch.']
    version=store.create_version(session,'manual',[{'channel':0,'start_ms':i*100,'end_ms':i*100+90,'text':text} for i,text in enumerate(texts)])
    ids=[r[0] for r in store.db.execute('SELECT id FROM revision_lines WHERE version_id=? ORDER BY t_start_ms',(version,))]
    claims=[{'kind':kind,'status':'open','text':text,'citations':[{'line_id':ids[i],'start_char':0,'end_char':len(text),'quote':text}]} for i,(kind,text) in enumerate(zip(['context','open_item','proposal'],texts))]
    with store.db:
        store.save_canonical_events(session,version,claims)
        store.db.execute("INSERT INTO notes_jobs VALUES (?,'ready','[]',NULL)",(session,))
    result=domain.audit(store,session)
    assert result['state']=='review_required'
    assert {item['type'] for item in result['issues']}=={'unreviewed_open_issue','unreviewed_proposal'}
    assert all(item['event_id']!=claims[0]['id'] for item in result['issues'])
    store.close()
