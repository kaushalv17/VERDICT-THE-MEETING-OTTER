"""Deepgram Nova-3 streaming worker. Audio always remains journaled locally."""
import asyncio
import json
import multiprocessing as mp
import os
import queue
import time
from urllib.parse import urlencode

import websockets


def keyterms(value):
    terms = [term.strip() for term in (value or '').split(',') if term.strip()]
    if len(terms) > 50 or any(len(term) > 80 for term in terms) or sum(len(term.encode('utf-8')) for term in terms) + len(terms) > 500:
        raise ValueError('Vocabulary exceeds the Deepgram limits used by VERDICT.')
    return terms


def stream_url(vocabulary, language='en-IN'):
    params = [('model','nova-3'), ('language', language), ('encoding','linear16'), ('sample_rate','16000'),
              ('interim_results','true'), ('smart_format','true'), ('punctuate','true'),
              ('diarize_model','latest'), ('endpointing','400'), ('mip_opt_out','true')]
    params.extend(('keyterm', term) for term in keyterms(vocabulary))
    return 'wss://api.deepgram.com/v1/listen?' + urlencode(params)


def translate(result, channel, origin, last_end):
    if result.get('type') != 'Results': return [], last_end
    alternatives = result.get('channel', {}).get('alternatives', [])
    if not alternatives: return [], last_end
    alt = alternatives[0]; text = alt.get('transcript', '').strip()
    if not text: return [], last_end
    final = result.get('is_final') is True
    words = alt.get('words') or []
    if not final:
        return [{'type':'transcript.partial','channel':channel,'text':text,
                 't_start_ms':origin+round(result.get('start',0)*1000),
                 't_end_ms':origin+round((result.get('start',0)+result.get('duration',0))*1000)}], last_end
    groups=[]
    for word in words:
        begin=origin+round(word.get('start',0)*1000); end=origin+round(word.get('end',0)*1000)
        if end <= last_end: continue
        speaker=word.get('speaker'); label=f'Channel {channel + 1} Speaker {speaker + 1}' if isinstance(speaker,int) else None
        if not groups or groups[-1]['speaker'] != label:
            groups.append({'type':'transcript.final','channel':channel,'text':'','t_start_ms':begin,'t_end_ms':end,'speaker':label})
        groups[-1]['text'] += (' ' if groups[-1]['text'] else '') + (word.get('punctuated_word') or word.get('word') or '')
        groups[-1]['t_end_ms']=end
    if not words:
        begin=origin+round(result.get('start',0)*1000); end=origin+round((result.get('start',0)+result.get('duration',0))*1000)
        if end>last_end: groups=[{'type':'transcript.final','channel':channel,'text':text,'t_start_ms':begin,'t_end_ms':end}]
    return groups, max([last_end]+[g['t_end_ms'] for g in groups])


async def _serve(inbox, outbox, channels, vocabulary, language):
    key=os.environ.get('DEEPGRAM_API_KEY','').strip()
    if not key: raise RuntimeError('Deepgram is not configured; set DEEPGRAM_API_KEY.')
    url=stream_url(vocabulary, language); sockets={}; origins={}; ends={}; final_end={}
    try:
        for ch in channels:
            sockets[ch]=await websockets.connect(url,additional_headers={'Authorization':'Token '+key},open_timeout=10,close_timeout=3,proxy=None)
        outbox.put({'type':'asr.status','state':'ready','engine':'deepgram-nova-3'})
        async def receive(ch, socket):
            async for message in socket:
                payload=json.loads(message)
                if ch not in origins: continue
                events, final_end[ch]=translate(payload,ch,origins[ch],final_end.get(ch,-1))
                for event in events: outbox.put(event)
        receivers=[asyncio.create_task(receive(ch,socket)) for ch,socket in sockets.items()]
        last_send=time.monotonic()
        while True:
            if any(task.done() for task in receivers): raise RuntimeError('Deepgram stream disconnected; live recognition is incomplete.')
            try: item=inbox.get_nowait()
            except queue.Empty:
                if time.monotonic()-last_send>5:
                    for socket in sockets.values(): await socket.send(json.dumps({'type':'KeepAlive'}))
                    last_send=time.monotonic()
                await asyncio.sleep(.02); continue
            if item is None: break
            frame, enqueued=item; ch=frame.channel
            if ch in ends and abs(frame.capture_ms-ends[ch])>2:
                raise RuntimeError('Capture discontinuity; cloud recognition stopped to preserve timestamps.')
            origins.setdefault(ch,frame.capture_ms); ends[ch]=frame.capture_ms+len(frame.pcm)//32
            await sockets[ch].send(frame.pcm); last_send=time.monotonic()
        for socket in sockets.values(): await socket.send(json.dumps({'type':'CloseStream'}))
        try: await asyncio.wait_for(asyncio.gather(*receivers),timeout=10)
        except asyncio.TimeoutError: raise RuntimeError('Deepgram finalization timed out; transcript coverage may be incomplete.')
    finally:
        for socket in sockets.values():
            try: await socket.close()
            except Exception: pass


def _run(inbox,outbox,channels,vocabulary,language):
    try: asyncio.run(_serve(inbox,outbox,channels,vocabulary,language))
    except Exception as exc:
        status=getattr(getattr(exc,'response',None),'status_code',None)
        reason={401:'Deepgram authentication failed.',403:'Deepgram access denied or credits unavailable.',402:'Deepgram credits unavailable.',429:'Deepgram rate limit reached.'}.get(status)
        outbox.put({'type':'asr.status','state':'unavailable','reason':reason or ('Deepgram unavailable or disconnected. Audio remains saved.' if not isinstance(exc,RuntimeError) else str(exc)[:200])})
    finally: outbox.put({'type':'asr.done'})


class DeepgramWorker:
    def __init__(self, channels, vocabulary, language='en-IN'):
        keyterms(vocabulary)
        ctx=mp.get_context('spawn'); self.inbox=ctx.Queue(maxsize=300); self.outbox=ctx.Queue(maxsize=300)
        self.thread=ctx.Process(target=_run,args=(self.inbox,self.outbox,channels,vocabulary,language),daemon=True); self.thread.start()
    def push(self,frame):
        if not self.thread.is_alive(): return False
        try: self.inbox.put_nowait((frame,time.monotonic())); return True
        except queue.Full: return False
    def finish(self):
        try: self.inbox.put_nowait(None); return True
        except queue.Full: return False
    def close(self):
        if self.thread.is_alive(): raise RuntimeError('Worker still active')
        for q in (self.inbox,self.outbox): q.cancel_join_thread(); q.close()
