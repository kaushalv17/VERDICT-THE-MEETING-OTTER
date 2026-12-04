"""Replay one retained production run in an isolated copy; no inference or writes to source."""
import asyncio, json, sqlite3, sys, tempfile
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'server'),str(ROOT/'bench')]
from receipts import app, intelligence, ollama_notes, reconciliation
from receipts.store import FrameStore
from receipts.evidence import LineRevision
from verdict3_score import score

async def main():
    source=sqlite3.connect(f'file:{(ROOT / "data/receipts.db").as_posix()}?mode=ro',uri=True)
    if len(sys.argv)>1:
        row=source.execute("SELECT id,session_id,version_id,metadata_json,diagnostics_json FROM intelligence_runs WHERE id=?",(sys.argv[1],)).fetchone()
    else:
        row=source.execute("SELECT id,session_id,version_id,metadata_json,diagnostics_json FROM intelligence_runs ORDER BY rowid DESC LIMIT 1").fetchone()
    if not row: raise RuntimeError('No retained production run')
    run,session,version,meta,diag=row; meta=json.loads(meta); diag=json.loads(diag)
    records=[d for d in diag if d.get('raw_response') is not None]
    rows=source.execute('SELECT id,text,t_start_ms,t_end_ms,channel,speaker FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id',(version,)).fetchall()
    lines=[LineRevision(r[0],1,*r[1:]) for r in rows]
    async def replay():
        remaining=iter(records)
        async def handler(request):
            body=json.loads(request.content)
            if body.get('keep_alive')==0: return httpx.Response(200,json={})
            record=next(remaining)
            if body.get('prompt')!=record['prompt'] or body.get('format')!=record['schema'] or body.get('model')!=record['model']:
                raise RuntimeError('Retained request differs; cannot claim same execution')
            return httpx.Response(200,json={'response':record['raw_response'],'done_reason':record.get('done_reason','stop')})
        return httpx.AsyncClient(base_url='http://replay.invalid',transport=httpx.MockTransport(handler))
    with tempfile.TemporaryDirectory() as folder:
        dest=sqlite3.connect(str(Path(folder)/'receipts.db')); source.backup(dest); dest.close(); source.close()
        with patch.object(ollama_notes,'notes_admission',lambda:None):
            client=await replay()
            async with client:
                direct,metadata=await intelligence.run(lines,version,client=client,diagnostics=[],mode='recorded_response_replay')
            client=await replay()
            with patch.object(app,'DATA',Path(folder)), patch.object(app,'recording_active',False), patch.object(app,'active_worker',None), patch.object(app,'extract',ollama_notes.extract), patch.object(app.httpx,'AsyncClient',lambda **kw:client), patch.object(app,'require_admin',lambda request:None):
                await app.process_notes(session)
                store=FrameStore(Path(folder)/'receipts.db')
                job=store.db.execute('SELECT state,error FROM notes_jobs WHERE session_id=?',(session,)).fetchone()
                if job[0]!='ready': raise RuntimeError(f'Production replay failed: {job}')
                persisted=store.canonical_events(session,version); store.close()
                detail=await app.session_detail(session,None)
            # Stable IDs are production persistence identities, assigned to both paths identically.
            store=FrameStore(Path(folder)/'receipts.db')
            with store.db: store.save_canonical_events(session,version,direct)
            direct=store.canonical_events(session,version); store.close()
            def state(groups):
                return [{k:g[k] for k in ('kind','text','owner','deadline','original_owner','original_deadline','owner_history','deadline_history','personal_acceptance','transitions') if k in g} for g in groups]
            benchmark=state(reconciliation.propose(direct,version)); production=state(detail['notes']['proposals'])
            assert direct==persisted and benchmark==production
            assert metadata['input_fingerprint']==meta['input_fingerprint']
            expected=json.loads((ROOT/'private-evaluation/verdict_3_expected.json').read_text(encoding='utf-8'))
            metrics=score(direct,reconciliation.propose(direct,version),expected,lines)
            print(json.dumps({'source_run_id':run,'model':meta['model'],'input_revision':version,'input_fingerprint':meta['input_fingerprint'],'mode':'retained production response replay, no inference','production_persistence_api_benchmark_equal':True,'benchmark_metrics':metrics,'entities':production,'summary':detail['summary']['text'] if detail['summary'] else None},ensure_ascii=True,indent=2))

if __name__=='__main__': asyncio.run(main())
