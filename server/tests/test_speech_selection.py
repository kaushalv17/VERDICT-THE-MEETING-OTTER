import asyncio
import queue
from server.receipts.speech_selection import choose

class Life:
    def __init__(self, alive=False): self.alive=alive; self.joined=0
    def is_alive(self): return self.alive
    def join(self, timeout): self.joined+=1
    def terminate(self): self.alive=False
class Worker:
    def __init__(self, state, engine, reason='denied'):
        self.thread=Life();self.outbox=queue.Queue();self.finished=False
        self.outbox.put({'type':'asr.status','state':state,'engine':engine,'reason':reason})
    def finish(self): self.finished=True;return True

def test_whisper_success_does_not_start_fallback():
    calls=[];w=Worker('ready','whisper-cuda')
    result=asyncio.run(choose('whisper',True,lambda:w,lambda:calls.append('cpu')))
    assert result==(w,'whisper-cuda',[]) and calls==[]

def test_guarded_fallback_only_after_failed_worker_stops():
    calls=[];failed=Worker('unavailable',None,'GPU admission denied');cpu=Worker('ready','zipformer')
    def fallback():
        assert failed.finished and failed.thread.joined and not failed.thread.is_alive()
        calls.append('cpu');return cpu
    worker,actual,failures=asyncio.run(choose('whisper',True,lambda:failed,fallback))
    assert worker is cpu and actual=='zipformer' and calls==['cpu']
    assert failures==[{'engine':'whisper','reason':'GPU admission denied'}]

def test_disabled_fallback_or_failed_cpu_leaves_audio_only():
    for enabled in (False,True):
        calls=[];gpu=Worker('unavailable',None,'GPU unavailable');cpu=Worker('unavailable',None,'CPU admission denied')
        worker,actual,failures=asyncio.run(choose('whisper',enabled,lambda:gpu,lambda:(calls.append(1),cpu)[1]))
        assert actual is None and len(failures)==(2 if enabled else 1)
        assert calls==([1] if enabled else []) and worker.finished

def test_constructor_failure_is_preserved_and_cpu_can_start():
    def broken(): raise RuntimeError('missing local model')
    cpu=Worker('ready','zipformer')
    worker,actual,failures=asyncio.run(choose('whisper',True,broken,lambda:cpu))
    assert worker is cpu and actual=='zipformer' and failures[0]['reason']=='missing local model'

def test_thread_that_cannot_be_stopped_prevents_fallback():
    calls=[];w=Worker('unavailable',None);w.thread=Life(True);w.thread.terminate=None
    _,actual,failures=asyncio.run(choose('whisper',True,lambda:w,lambda:calls.append(1)))
    assert actual is None and not calls and 'did not stop' in failures[-1]['reason']


def test_cancelled_startup_requests_worker_shutdown():
    worker=Worker('ready','whisper-cuda');worker.outbox=queue.Queue();worker.thread=Life(True)
    async def run():
        task=asyncio.create_task(choose('whisper',False,lambda:worker,lambda:None))
        await asyncio.sleep(.01);task.cancel()
        try: await task
        except asyncio.CancelledError: pass
    asyncio.run(run())
    assert worker.finished and not worker.thread.is_alive()
