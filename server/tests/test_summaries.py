import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts import summaries,domain,sharing


def test_summary_revision_and_share_scope(tmp_path):
    store=FrameStore(tmp_path/'test.db'); meeting=store.start('Sprint',True); store.stop(meeting)
    version=store.create_version(meeting,'manual',[{'channel':0,'start_ms':100,'end_ms':500,'text':'We chose PostgreSQL.'}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    claim={'kind':'decision','status':'accepted','text':'Use PostgreSQL','citations':[{'line_id':line,'start_char':0,'end_char':20,'quote':'We chose PostgreSQL.'}]}
    with store.db:
        store.save_canonical_events(meeting,version,[claim]); summaries.generate(store,meeting,version,[claim])
    assert summaries.current(store,meeting,version)['review_state']=='unreviewed'
    assert sharing.make_snapshot(store,meeting,version)['summary']=='No approved summary is available.'
    domain.review(store,meeting,claim['id'],'approve','unreviewed',{})
    assert summaries.edit(store,meeting,version,1,'Reviewed: we chose PostgreSQL.',True)==2
    with pytest.raises(RuntimeError): summaries.edit(store,meeting,version,1,'Stale edit',True)
    snapshot=sharing.make_snapshot(store,meeting,version,True)
    assert snapshot['summary']=='Reviewed: we chose PostgreSQL.'
    assert snapshot['records'][0]['evidence'][0]['quote']=='We chose PostgreSQL.'
    assert 'evidence' not in sharing.make_snapshot(store,meeting,version)['records'][0]
    entity=domain.entities(store)[0]
    domain.revise(store,entity['id'],1,{'text':'Use PostgreSQL for the service'},'Clarification')
    assert summaries.current(store,meeting,version)['stale']
    assert summaries.edit(store,meeting,version,2,'Reviewed clarification.',True)==3
    domain.review(store,meeting,claim['id'],'reopen','approved',{})
    assert summaries.current(store,meeting,version)['stale']
    assert sharing.make_snapshot(store,meeting,version)['summary']=='No approved summary is available.'
    other=store.start('Secret',True); store.stop(other)
    other_version=store.create_version(other,'manual',[{'channel':0,'start_ms':0,'end_ms':1,'text':'Secret'}])
    with pytest.raises(LookupError): sharing.make_snapshot(store,meeting,other_version,True)
    store.create_version(meeting,'manual',[{'channel':0,'start_ms':0,'end_ms':1,'text':'Corrected'}])
    assert summaries.current(store,meeting,version)['stale']
    assert sharing.make_snapshot(store,meeting,version)['summary']=='No approved summary is available.'
    store.close()


def test_empty_extraction_produces_reviewable_excerpts(tmp_path):
    store=FrameStore(tmp_path/'empty.db'); meeting=store.start('Empty',True); store.stop(meeting)
    version=store.create_version(meeting,'manual',[{'channel':0,'start_ms':0,'end_ms':100,'text':'Hello.'}])
    with store.db:
        assert summaries.generate(store,meeting,version,[]) == 1
    draft=summaries.current(store,meeting,version)
    assert draft['review_state']=='unreviewed' and '[00:00] Hello.' in draft['text']
    assert 'incomplete or inaccurate' in draft['text']
    with pytest.raises(ValueError): sharing.create(store,meeting,version,24)
    summaries.edit(store,meeting,version,1,draft['text'],True)
    link=sharing.create(store,meeting,version,24)
    assert sharing.read(store.db,link['token'])['summary']==draft['text']
    with store.db: store.db.execute('UPDATE share_tokens SET revoked_at=CURRENT_TIMESTAMP WHERE id=?',(link['id'],))
    assert sharing.read(store.db,link['token']) is None
    store.close()


def test_summary_separates_conversation_decision_from_human_review():
    claims=[{'id':'p','kind':'decision','event_type':'decision','status':'proposed','text':'Consider a rollout','citations':[{'quote':'We could consider a rollout.'}]}]
    text,ids=summaries.render('v',claims)
    assert 'proposed in conversation' in text and 'human review pending' in text
    assert 'confirmed in conversation' not in text and ids==['p']
