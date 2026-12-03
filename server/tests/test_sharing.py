import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts import sharing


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
    share=sharing.create(store,one,version,24)
    row=store.db.execute('SELECT token_hash FROM share_tokens').fetchone()
    assert share['token'] not in row[0]
    with TestClient(sharing.app) as client:
        response=client.get('/s/'+share['token'])
        assert response.status_code==200 and 'Private meeting' in response.text
        assert 'Other meeting' not in response.text and 'Private text' not in response.text
        assert client.get('/s/invalid').status_code==404
        assert client.get('/api/bootstrap').status_code==404
        assert client.post('/api/sessions').status_code in (404,405)
        with store.db: store.db.execute('UPDATE share_tokens SET expires_at=? WHERE id=?',((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),share['id']))
        assert client.get('/s/'+share['token']).status_code==404
        with store.db: store.db.execute("UPDATE share_tokens SET expires_at=?,revoked_at='now' WHERE id=?",((datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),share['id']))
        assert client.get('/s/'+share['token']).status_code==404
    store.close()
