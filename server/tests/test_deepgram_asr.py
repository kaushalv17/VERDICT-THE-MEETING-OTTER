import asyncio
import json
import queue
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
import pytest
from server.receipts import deepgram_asr as dg


def test_query_and_vocabulary():
    p=parse_qs(urlsplit(dg.stream_url('Alpha, Database API')).query)
    assert p['model']==['nova-3'] and p['language']==['en-IN']
    assert p['keyterm']==['Alpha','Database API'] and 'keywords' not in p
    assert p['mip_opt_out']==['true'] and p['diarize_model']==['latest']
    with pytest.raises(ValueError): dg.keyterms(','.join(['x']*51))


def test_results_partial_final_speaker_timestamps_and_deduplication():
    result={'type':'Results','start':0,'duration':2,'channel':{'alternatives':[{'transcript':'hello there','words':[{'word':'hello','start':0.1,'end':0.3,'speaker':0},{'word':'there','start':0.4,'end':0.7,'speaker':1}]}]}}
    events,end=dg.translate(result,1,12000,-1)
    assert events[0]['type']=='transcript.partial' and end==-1
    result['is_final']=True; result['speech_final']=False
    events,end=dg.translate(result,1,12000,-1)
    assert [e['speaker'] for e in events]==['Channel 2 Speaker 1','Channel 2 Speaker 2']
    assert events[0]['t_start_ms']==12100 and end==12700
    assert dg.translate(result,1,12000,end)[0]==[]


def test_missing_key_is_sanitized(monkeypatch):
    monkeypatch.delenv('DEEPGRAM_API_KEY',raising=False)
    out=queue.Queue(); dg._run(queue.Queue(),out,[0],'','en-IN')
    assert 'not configured' in out.get()['reason']; assert out.get()['type']=='asr.done'


def test_forwards_only_pcm_and_closes(monkeypatch):
    class Socket:
        def __init__(self): self.sent=[]; self.done=asyncio.Event()
        async def send(self,value):
            self.sent.append(value)
            if isinstance(value,str) and json.loads(value)['type']=='CloseStream': self.done.set()
        def __aiter__(self): return self
        async def __anext__(self): await self.done.wait(); raise StopAsyncIteration
        async def close(self): pass
    socket=Socket(); seen={}
    async def connect(url,**kwargs): seen.update(kwargs); return socket
    monkeypatch.setenv('DEEPGRAM_API_KEY','private-test-key'); monkeypatch.setattr(dg.websockets,'connect',connect)
    inbox=queue.Queue();out=queue.Queue();inbox.put((SimpleNamespace(channel=0,pcm=b'\x01\x02',capture_ms=1500),0));inbox.put(None)
    asyncio.run(dg._serve(inbox,out,[0],'','en-IN'))
    assert out.get()['engine']=='deepgram-nova-3'
    assert socket.sent[0]==b'\x01\x02' and json.loads(socket.sent[-1])['type']=='CloseStream'
    assert seen['additional_headers']['Authorization'].startswith('Token ')
