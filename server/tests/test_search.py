import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts import search


def test_search_uses_selected_revision_and_rebuilds(tmp_path):
    store=FrameStore(tmp_path/'search.db')
    session=store.start('Planning meeting',True); store.stop(session)
    store.create_version(session,'manual',[{'channel':0,'start_ms':1234,'end_ms':2000,'text':'Old database choice'}])
    assert search.search(store,'database')[0]['timestamp_ms']==1234
    store.create_version(session,'manual',[{'channel':0,'start_ms':2200,'end_ms':3000,'text':'New deployment plan'}])
    assert search.search(store,'database')==[]
    assert search.search(store,'deployment')[0]['timestamp_ms']==2200
    assert search.search(store,'meeting')[0]['kind']=='meeting'
    store.close()


def test_search_omits_archived_meetings(tmp_path):
    store=FrameStore(tmp_path/'archive.db')
    session=store.start('Archive example',True); store.stop(session)
    store.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':1,'text':'archivable content'}])
    assert search.search(store,'archivable')
    with store.db: store.db.execute('UPDATE sessions SET archived=1 WHERE id=?',(session,))
    assert not search.search(store,'archivable')
    assert not search.search(store,'archive')
    store.close()


def test_historical_question_returns_grounded_current_records(tmp_path):
    from receipts import history,domain
    store=FrameStore(tmp_path/'history.db')
    session=store.start('Sprint',True);store.stop(session)
    version=store.create_version(session,'manual',[{'channel':0,'start_ms':100,'end_ms':1000,'text':'Rahul owns database testing.'}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    claim={'kind':'action','text':'Database testing','status':'assigned','owner':'Rahul','citations':[{'line_id':line,'start_char':0,'end_char':28,'quote':'Rahul owns database testing.'}]}
    with store.db: store.save_canonical_events(session,version,[claim])
    assert all(r['kind']!='commitment' for r in history.retrieve(store,'Who owns database testing?')['results'])
    domain.review(store,session,claim['id'],'approve','unreviewed',{})
    result=history.retrieve(store,'Who owns database testing?')
    record=next(r for r in result['results'] if r['kind']=='commitment')
    assert record['record']['owner']=='Rahul' and record['source_event_id']==claim['id']
    assert history.retrieve(store,'What is the quantum warp drive?')['status']=='insufficient_evidence'
    with store.db: store.db.execute('UPDATE sessions SET archived=1 WHERE id=?',(session,))
    assert history.retrieve(store,'Who owns database testing?')['status']=='insufficient_evidence'
    store.close()


def test_historical_reviewed_revision_is_distinguished_from_current(tmp_path):
    from receipts import history,domain,answering
    store=FrameStore(tmp_path/'history-revisions.db')
    session=store.start('Inventory planning',True);store.stop(session)
    quote='Mina will audit inventory by Tuesday.'
    version=store.create_version(session,'manual',[{'channel':0,'start_ms':100,'end_ms':1000,'text':quote}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    claim={'kind':'action','text':'Audit inventory','status':'assigned','owner':'Mina','deadline':'Tuesday','citations':[{'line_id':line,'start_char':0,'end_char':len(quote),'quote':quote}]}
    with store.db: store.save_canonical_events(session,version,[claim])
    domain.review(store,session,claim['id'],'approve','unreviewed',{})
    item=domain.entities(store)[0]
    domain.revise(store,item['id'],1,{'deadline':'Thursday'},'Reviewer correction')
    results=history.retrieve(store,'What was the previous deadline for inventory?')['results']
    old=next(r for r in results if r.get('historical_revision'))
    current=next(r for r in results if r.get('record') and not r.get('historical_revision'))
    assert old['record']['deadline']=='Tuesday' and current['record']['deadline']=='Thursday'
    sources=answering.source_material(store,results)
    assert any('Historical reviewed revision' in s['text'] and 'Tuesday' in s['text'] for s in sources)
    assert any('Current reviewed record' in s['text'] and 'Thursday' in s['text'] for s in sources)
    store.close()


def test_generic_outstanding_and_audit_span_visible_meetings(tmp_path):
    from receipts import history,domain
    store=FrameStore(tmp_path/'multi.db')
    ids=[]
    for title,quote,task,owner in [('Planning','Lena will inspect valves.','Inspect valves','Lena'),('Review','Omar will test controls.','Test controls','Omar'),('Archived','Mei will check sensors.','Check sensors','Mei')]:
        sid=store.start(title,True);store.stop(sid);ids.append(sid)
        version=store.create_version(sid,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':quote}])
        line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
        claim={'kind':'action','text':task,'status':'assigned','owner':owner,'citations':[{'line_id':line,'start_char':0,'end_char':len(quote),'quote':quote}]}
        with store.db:
            store.save_canonical_events(sid,version,[claim])
            store.db.execute("INSERT INTO notes_jobs VALUES (?, 'ready', '[]', NULL)",(sid,))
        domain.review(store,sid,claim['id'],'approve','unreviewed',{})
    with store.db: store.db.execute('UPDATE sessions SET archived=1 WHERE id=?',(ids[-1],))
    results=history.retrieve(store,'What are the outstanding commitments?')['results']
    assert {r['meeting_title'] for r in results}=={'Planning','Review'}
    assert all(r['record']['owner'] in ('Lena','Omar') and r['source_event_id'] for r in results)
    findings=history.retrieve(store,'What unresolved issues need attention?')['results']
    assert {r['meeting_title'] for r in findings}=={'Planning','Review'}
    assert any(r['finding_type']=='missing_deadline' and r['source_event_id'] for r in findings)
    store.close()


def test_why_and_cross_meeting_changes_do_not_invent_explanations(tmp_path):
    from receipts import history,domain
    store=FrameStore(tmp_path/'questions.db')
    first=store.start('Earlier',True);store.stop(first)
    quote='Mira will inspect the rotor by Tuesday.'
    v=store.create_version(first,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':quote}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(v,)).fetchone()[0]
    claim={'kind':'action','text':'Inspect rotor','status':'assigned','owner':'Mira','deadline':'Tuesday','citations':[{'line_id':line,'start_char':0,'end_char':len(quote),'quote':quote}]}
    with store.db:store.save_canonical_events(first,v,[claim])
    domain.review(store,first,claim['id'],'approve','unreviewed',{})
    entity=domain.entities(store)[0];domain.revise(store,entity['id'],1,{'deadline':'Thursday'},'Reviewed correction')
    second=store.start('Later',True);store.stop(second)
    store.create_version(second,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':'We discussed the rotor.'}])
    result=history.retrieve(store,'What changed since the previous meeting?')
    assert any(r.get('historical_revision') and r['record']['deadline']=='Tuesday' for r in result['results'])
    assert any(r.get('record',{}).get('deadline')=='Thursday' for r in result['results'])
    assert 'not an automatically determined comparison' in result['message']
    why=history.retrieve(store,'Why was the rotor decision made?')
    assert 'reason is unavailable' in why['message'].lower()
    store.close()


def test_topic_search_distinguishes_completed_from_current(tmp_path):
    from receipts import history, domain, answering
    store=FrameStore(tmp_path/'lifecycle.db')
    sid=store.start('Maintenance',True);store.stop(sid)
    quote='Asha will inspect the pump.'
    version=store.create_version(sid,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':quote}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    event={'kind':'action','text':'Inspect the pump','status':'assigned','owner':'Asha','citations':[{'line_id':line,'start_char':0,'end_char':len(quote),'quote':quote}]}
    with store.db: store.save_canonical_events(sid,version,[event])
    domain.review(store,sid,event['id'],'approve','unreviewed',{})
    entity=domain.entities(store)[0]
    domain.revise(store,entity['id'],1,{'status':'completed'},'Verified complete')
    current=history.retrieve(store,'Who currently owns the pump task?')['results']
    assert not any(r.get('record') for r in current)
    completed=history.retrieve(store,'Which pump tasks were completed?')['results']
    assert any(r.get('record',{}).get('status')=='completed' for r in completed)
    assert any('Completed reviewed record' in s['text'] for s in answering.source_material(store,completed))
    historical=history.retrieve(store,'What was the previous owner of the pump task?')['results']
    assert any(r.get('historical_revision') for r in historical)
    store.close()
