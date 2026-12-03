import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts.jobs import history


def test_processing_attempts_survive_restart_and_recovery(tmp_path):
    path=tmp_path/'jobs.db'; store=FrameStore(path)
    session=store.start('fixture',True); store.stop(session)
    version=store.create_version(session,'manual',[{'channel':0,'start_ms':0,'end_ms':1,'text':'Example'}])
    with store.db: store.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?, 'queued', NULL, NULL)",(session,))
    with store.db: store.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?, 'processing', NULL, NULL)",(session,))
    assert len(history(store.db,session))==1 and history(store.db,session)[0]['input_version']==version
    with store.db: store.db.execute("UPDATE notes_jobs SET state='unavailable',error='Interrupted' WHERE session_id=?",(session,))
    store.close(); store=FrameStore(path)
    assert history(store.db,session)[0]['error']=='Interrupted'
    with store.db: store.db.execute("INSERT OR REPLACE INTO notes_jobs VALUES (?, 'queued', NULL, NULL)",(session,))
    assert len(history(store.db,session))==2
    store.close()
