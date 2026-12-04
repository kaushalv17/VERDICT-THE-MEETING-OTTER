import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts import sharing, domain
import pytest


def test_share_scope_expiry_revocation_and_read_only(tmp_path, monkeypatch):
    monkeypatch.setenv('VERDICT_DATA_DIR',str(tmp_path))
    store=FrameStore(tmp_path/'receipts.db')
    one=store.start('Private meeting',True); store.stop(one)
    version=store.create_version(one,'manual',[{'channel':0,'start_ms':0,'end_ms':1,'text':'Private text'}])
    two=store.start('Other meeting',True); store.stop(two)
    other=store.create_version(two,'manual',[{'channel':0,'start_ms':0,'end_ms':1,'text':'Other private text'}])
    try:
        sharing.create(store,one,other,24)
        assert False, 'cross-meeting version must be rejected'
    except LookupError: pass
    with pytest.raises(ValueError, match='Approve'):
        sharing.create(store,one,version,24)
    line=store.db.execute('SELECT id FROM revision_lines WHERE version_id=?',(version,)).fetchone()[0]
    claim={'kind':'decision','status':'accepted','text':'Reviewed <script>alert(1)</script>','citations':[{'line_id':line,'start_char':0,'end_char':12,'quote':'Private text'}]}
    with store.db: store.save_canonical_events(one,version,[claim])
    domain.review(store,one,claim['id'],'approve','unreviewed',{})
    share=sharing.create(store,one,version,24)
    entity=domain.entities(store)[0]
    domain.revise(store,entity['id'],1,{'text':'Updated reviewed decision'},'Correction')
    updated=sharing.make_snapshot(store,one,version)
    assert len(updated['records'][0]['history'])==2
    row=store.db.execute('SELECT token_hash FROM share_tokens').fetchone()
    assert share['token'] not in row[0]
    with TestClient(sharing.app) as client:
        response=client.get('/s/'+share['token'])
        assert response.status_code==200 and 'Private meeting' in response.text
        assert 'Other meeting' not in response.text and 'Private text' not in response.text
        assert '<h2>Decisions</h2>' in response.text and '&lt;script&gt;' in response.text
        assert 'Updated reviewed decision' not in response.text  # snapshot is immutable
        assert '<script>' not in response.text and version not in response.text and '<pre>' not in response.text
        assert response.headers['cache-control']=='no-store'
        assert client.get('/api/sessions/'+one+'/audio/0').status_code==404
        assert client.get('/s/invalid').status_code==404
        assert client.get('/api/bootstrap').status_code==404
        assert client.post('/api/sessions').status_code in (404,405)
        with store.db: store.db.execute('UPDATE share_tokens SET expires_at=? WHERE id=?',((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),share['id']))
        assert client.get('/s/'+share['token']).status_code==404
        with store.db: store.db.execute("UPDATE share_tokens SET expires_at=?,revoked_at='now' WHERE id=?",((datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),share['id']))
        assert client.get('/s/'+share['token']).status_code==404
    store.close()
