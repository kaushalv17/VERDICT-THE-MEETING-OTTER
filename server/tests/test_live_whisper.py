from types import SimpleNamespace
import numpy as np
from server.receipts.live_whisper import WhisperStreaming


def test_overlap_commits_once_and_flushes_trailing_words():
    class Engine:
        def __init__(self): self.calls = 0
        def transcribe(self, audio, **kwargs):
            assert kwargs['word_timestamps'] is True
            self.calls += 1
            # First window spans 0-8s; after rollover its start is 5s.
            if self.calls == 1:
                words = [(1, 1.5, ' Hello'), (5.5, 5.9, ' Engineering'), (7, 7.5, ' College')]
            else:
                words = [(.5, .9, ' Engineering'), (2, 2.5, ' College'), (3, 3.4, ' continues')]
            return [SimpleNamespace(words=[SimpleNamespace(start=a, end=b, word=t) for a,b,t in words])], None
    worker = WhisperStreaming.__new__(WhisperStreaming)
    worker.np = np
    worker.engine = Engine()
    worker.buffers = {}
    worker.vocabulary = ''
    worker.update_seconds = 8
    first = worker.accept(0, b'\0' * (8 * 32000), 0)
    last = worker.flush()
    assert [e['text'] for e in first + last] == ['Hello Engineering', 'College continues']
    assert not worker.flush()


def test_fractional_interval_and_vocabulary_reach_decoder():
    calls = []
    class Engine:
        def transcribe(self, audio, **kwargs):
            calls.append(kwargs['initial_prompt'])
            return [], None
    worker = WhisperStreaming.__new__(WhisperStreaming)
    worker.np = np
    worker.engine = Engine()
    worker.buffers = {}
    worker.vocabulary = 'Acme, Priya'
    worker.update_seconds = 1.25
    worker.accept(0, b'\0' * 32000, 0)
    assert calls == []
    worker.accept(0, b'\0' * 8000, 1000)
    assert calls == ['Acme, Priya']


def test_rolling_final_requires_agreement_and_preserves_tail():
    class Engine:
        def __init__(self): self.calls=0
        def transcribe(self,audio,**kwargs):
            self.calls+=1
            if self.calls==1: words=[(1,1.4,' Rahul'),(5,5.4,' builds')]
            elif self.calls==2: words=[(1,1.4,' Rahul'),(5,5.4,' builds'),(7,7.4,' API')]
            else: words=[(.6,1.0,' builds'),(2.6,3.0,' API')]
            return [SimpleNamespace(words=[SimpleNamespace(start=a,end=b,word=t) for a,b,t in words])],None
    worker=WhisperStreaming.__new__(WhisperStreaming);worker.np=np;worker.engine=Engine();worker.buffers={};worker.vocabulary='';worker.update_seconds=7;worker.stable_prefix=True
    partial=worker.accept(0,b'\0'*(7*32000),0)
    final=worker.accept(0,b'\0'*32000,7000)
    assert partial[0]['type']=='transcript.partial'
    assert final[0]['type']=='transcript.final' and final[0]['text']=='Rahul builds'
    assert worker.flush()[0]['text']=='API'


def test_unstable_rolling_context_is_bounded_and_marks_coverage_degraded():
    class Engine:
        def __init__(self): self.calls=0
        def transcribe(self,audio,**kwargs):
            self.calls+=1
            word=' Alpha' if self.calls==1 else ' Beta'
            return [SimpleNamespace(words=[SimpleNamespace(start=1,end=1.4,word=word)])],None
    worker=WhisperStreaming.__new__(WhisperStreaming);worker.np=np;worker.engine=Engine();worker.buffers={};worker.vocabulary='';worker.update_seconds=2;worker.stable_prefix=True
    assert worker.accept(0,b'\0'*(8*32000),0)[0]['type']=='transcript.partial'
    events=worker.accept(0,b'\0'*(4*32000),8000)
    assert any(e['type']=='asr.status' and e['state']=='degraded' for e in events)
    assert len(worker.buffers[0]['pcm'])<=3*32000
    assert not any(e['type']=='transcript.final' for e in events)


def test_vad_silence_rolls_without_claiming_missing_speech():
    class Engine:
        def transcribe(self,audio,**kwargs): return [],SimpleNamespace(duration_after_vad=0)
    worker=WhisperStreaming.__new__(WhisperStreaming);worker.np=np;worker.engine=Engine();worker.buffers={};worker.vocabulary='';worker.update_seconds=2;worker.stable_prefix=True
    assert worker.accept(0,b'\0'*(8*32000),0)==[]
    assert len(worker.buffers[0]['pcm'])==3*32000
