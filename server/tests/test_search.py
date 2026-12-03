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
