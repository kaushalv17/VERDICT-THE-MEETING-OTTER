import sys
from pathlib import Path
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts import domain, history, sharing, summaries
from receipts.store import FrameStore


def test_fixture_backed_two_meeting_review_history_and_share(tmp_path, monkeypatch):
    monkeypatch.setenv('VERDICT_DATA_DIR',str(tmp_path))
    store=FrameStore(tmp_path/'receipts.db')
    first=store.start('Operations planning',True);store.stop(first)
    text='Nora will audit the inventory.'
    version=store.create_version(first,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':text}])
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    action={'kind':'action','text':'Audit the inventory','status':'assigned','owner':'Nora','deadline':None,'citations':[{'line_id':line,'start_char':0,'end_char':len(text),'quote':text}]}
    with store.db:
        store.save_canonical_events(first,version,[action]);summaries.generate(store,first,version,[action]);store.db.execute("INSERT INTO notes_jobs VALUES (?, 'ready', '[]', NULL)",(first,))
    assert domain.event_evidence(store,action['id'])['citation_valid']
    assert any(x['type']=='unreviewed_candidate' for x in domain.audit(store,first)['issues'])
    domain.review(store,first,action['id'],'approve','unreviewed',{})
    item=domain.entities(store)[0]
    assert any(x['type']=='missing_deadline' for x in domain.audit(store,first)['issues'])
    domain.revise(store,item['id'],1,{'owner':'Lena'},'Manual correction')
    domain.revise(store,item['id'],2,{'deadline':'Thursday'},'Manual correction')
    assert not any(x['type']=='missing_deadline' for x in domain.audit(store,first)['issues'])
    assert domain.entities(store)[0]['personal_acceptance']=='unknown'
    result=history.retrieve(store,'What was the previous owner of inventory?')
    assert any(r.get('historical_revision') and r['record']['owner']=='Nora' for r in result['results'])
    second=store.start('Research planning',True);store.stop(second)
    decision_text='We chose weekly sampling.'
    version2=store.create_version(second,'manual',[{'channel':0,'start_ms':0,'end_ms':1000,'text':decision_text}])
    line2=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version2,)).fetchone()[0]
    decision={'kind':'decision','text':'Use weekly sampling','status':'accepted','citations':[{'line_id':line2,'start_char':0,'end_char':len(decision_text),'quote':decision_text}]}
    with store.db: store.save_canonical_events(second,version2,[decision])
    assert domain.event_evidence(store,decision['id'])['citation_valid']
    domain.review(store,second,decision['id'],'approve','unreviewed',{})
    assert len(domain.entities(store))==2
    summaries.edit(store,first,version,1,'Reviewed inventory plan.',True)
    share=sharing.create(store,first,version,1,True)
    with TestClient(sharing.app) as client:
        before=client.get('/s/'+share['token'])
        assert before.status_code==200 and 'Reviewed inventory plan.' in before.text and 'Lena' in before.text
        assert 'weekly sampling' not in before.text and text in before.text
        domain.revise(store,item['id'],3,{'deadline':'Friday'},'Manual correction')
        after=client.get('/s/'+share['token'])
        assert after.text==before.text
        with store.db: store.db.execute("UPDATE share_tokens SET revoked_at='now' WHERE id=?",(share['id'],))
        assert client.get('/s/'+share['token']).status_code==404
    store.close()


def test_live_companion_to_review_and_revoked_snapshot(tmp_path, monkeypatch):
    """Synthetic audio/transcript and canonical events; no model inference occurs."""
    import json
    import time
    from receipts import companion, companion_core
    from receipts.audio import Frame
    monkeypatch.setattr(companion,'DATA',tmp_path)
    monkeypatch.setenv('VERDICT_DATA_DIR',str(tmp_path))
    store=FrameStore(tmp_path/'receipts.db')
    sid=store.start('Synthetic release rehearsal',True)
    with store.db:
        store.db.execute("INSERT INTO meeting_participation(session_id,provider,mode,admission_confirmed,notice_confirmed,companion_enabled,last_heartbeat) VALUES (?, 'Manual capture','manual',0,1,1,?)",(sid,time.time()))
    store.append(sid,Frame(0,0,0,b'\0\0'*3200))
    statements=['The team chose the blue design.','Dana will inspect the equipment by Tuesday.','Dana agreed to complete the inspection by Thursday.']
    for i,text in enumerate(statements):
        store.add_line(sid,{'channel':0,'t_start_ms':i*50,'t_end_ms':i*50+45,'text':text})
    with TestClient(companion.app) as client:
        headers=[]
        for name in ('First','Second','Late'):
            db=companion_core.connect(tmp_path/'receipts.db')
            try: token=companion_core.issue(db,sid,name,'full',30)
            finally: db.close()
            response=client.post('/companion/redeem',json={'token':token,'name':name})
            assert response.status_code==200
            headers.append({'Authorization':'Bearer '+response.json()['session_token']})
        private=client.post('/companion/questions',headers=headers[0],json={'question':'What decisions were discussed?'})
        catchup=client.post('/companion/questions',headers=headers[2],json={'question':'Catch me up','period':'before_entry'})
        assert private.json()['mode']=='extractive' and private.json()['sources']
        assert len(catchup.json()['sources'])==3
        assert client.get('/companion/questions',headers=headers[1]).json()['questions']==[]
        assert client.post('/companion/questions',headers=headers[1],json={'question':'x','participant_id':'First'}).status_code==422
        other=store.start('Different meeting',True)
        store.add_line(other,{'channel':0,'t_start_ms':0,'t_end_ms':10,'text':'OTHER MEETING SECRET'})
        assert 'OTHER MEETING SECRET' not in json.dumps(client.get('/companion/state',headers=headers[0]).json())
        store.stop(other);store.stop(sid)
        assert client.get('/companion/state',headers=headers[0]).status_code==403
    lines=[{'channel':0,'start_ms':i*50,'end_ms':i*50+45,'text':text} for i,text in enumerate(statements)]
    version=store.create_version(sid,'manual',lines)
    ids=[r[0] for r in store.db.execute('SELECT id FROM revision_lines WHERE version_id=? ORDER BY t_start_ms',(version,))]
    decision={'kind':'decision','text':'Use the blue design','status':'accepted','citations':[{'line_id':ids[0],'start_char':0,'end_char':len(statements[0]),'quote':statements[0]}]}
    action={'kind':'action','text':'Inspect the equipment','status':'assigned','owner':'Dana','deadline':'Tuesday','citations':[{'line_id':ids[1],'start_char':0,'end_char':len(statements[1]),'quote':statements[1]}]}
    with store.db:
        store.save_canonical_events(sid,version,[decision,action])
        summaries.generate(store,sid,version,[decision,action])
        store.db.execute("INSERT INTO notes_jobs VALUES (?, 'ready', '[]', NULL)",(sid,))
    assert any(i['type']=='unreviewed_candidate' for i in domain.audit(store,sid)['issues'])
    for event in (decision,action): domain.review(store,sid,event['id'],'approve','unreviewed',{})
    entities=domain.entities(store)
    assert {e['kind'] for e in entities}=={'decision','commitment'}
    commitment=next(e for e in entities if e['kind']=='commitment')
    domain.revise(store,commitment['id'],1,{'deadline':'Thursday'},'Human reviewed correction')
    assert any(r.get('historical_revision') and r['record']['deadline']=='Tuesday' for r in history.retrieve(store,'What was the previous deadline for equipment?')['results'])
    assert domain.event_evidence(store,action['id'])['citation_valid']
    summaries.edit(store,sid,version,1,'Reviewed rehearsal summary.',True)
    share=sharing.create(store,sid,version,1,True)
    with TestClient(sharing.app) as share_client:
        response=share_client.get('/s/'+share['token'])
        assert response.status_code==200 and 'Reviewed rehearsal summary.' in response.text
        assert 'What decisions were discussed?' not in response.text
        with store.db: store.db.execute("UPDATE share_tokens SET revoked_at='now' WHERE id=?",(share['id'],))
        assert share_client.get('/s/'+share['token']).status_code==404
    store.close()
