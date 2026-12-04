"""Opt-in, process-isolated rolling Whisper transcription. No model downloads."""
import os
import queue
import multiprocessing as mp
import time
from pathlib import Path


class WhisperStreaming:
    def __init__(self, model_dir, vocabulary=None, update_seconds=None, language='en'):
        from .refine_worker import configure_cuda, admit
        import numpy as np
        self.np = np
        model = Path(model_dir)
        if not all((model / name).is_file() for name in ('model.bin', 'config.json', 'tokenizer.json')):
            raise RuntimeError('Local Whisper model is missing; audio remains saved')
        configure_cuda(Path(os.environ.get('VERDICT_CUDA_DLL_DIR', model.parents[1] / 'runtime' / 'cuda12')))
        admit('cuda')
        from faster_whisper import WhisperModel
        self.engine = WhisperModel(str(model), device='cuda', compute_type='int8_float16', local_files_only=True, cpu_threads=2)
        self.buffers = {}
        self.vocabulary = (vocabulary if vocabulary is not None else os.environ.get('VERDICT_ASR_VOCABULARY', ''))[:1000]
        self.update_seconds = max(0.5, min(8.0, float(update_seconds or os.environ.get('VERDICT_WHISPER_UPDATE_SECONDS', '2'))))
        self.stable_prefix = True
        self.language = language
        self.detected_languages = {}

    def _decode(self, channel, final, rollover=False):
        state = self.buffers[channel]
        if not state['pcm']:
            return []
        audio = self.np.frombuffer(bytes(state['pcm']), dtype='<i2').astype(self.np.float32) / 32768.0
        decode_started=time.monotonic()
        segments, info = self.engine.transcribe(audio, language=None if getattr(self,'language','en')=='auto' else getattr(self,'language','en'), beam_size=3, vad_filter=True,
                                             word_timestamps=True, condition_on_previous_text=False,
                                             initial_prompt=self.vocabulary or None)
        if getattr(self,'language','en')=='auto' and getattr(info,'language',None):
            self.detected_languages[channel]={'language':info.language,'probability':getattr(info,'language_probability',None)}
        words = []
        for segment in segments:
            for word in segment.words or []:
                start = state['start'] + int(word.start * 1000)
                end = state['start'] + int(word.end * 1000)
                words.append((start, end, word.word))
        decode_ms=(time.monotonic()-decode_started)*1000
        if not words and getattr(info,'duration_after_vad',None)==0:
            # Retract a stale partial when VAD explicitly reports silence. Do not
            # persist it as a final transcript or classify the silence as a gap.
            events = ([{'type':'transcript.partial','channel':channel,'text':'',
                        't_start_ms':state['start'],'t_end_ms':state['end']}]
                      if state['last'] else [])
            state['last']=''; state['hypothesis']=[]
            if final:
                self.buffers.pop(channel)
            elif rollover:
                trim=max(0,len(state['pcm'])-3*32000); trim-=trim%2
                del state['pcm'][:trim]; state['start']+=trim//32
                state['committed']=max(state['committed'],state['start'])
                state['decoded']=len(state['pcm'])/32000
            return events
        # Commit only words safely before the trailing context. The overlap gives the
        # next decode acoustic context while the committed timestamp prevents repeats.
        cutoff = state['end'] if final else state['end'] - 2000
        uncommitted = [w for w in words if (w[0] + w[1]) / 2 > state['committed']]
        eligible = [w for w in uncommitted if not rollover or (w[0] + w[1]) / 2 <= cutoff]
        if rollover and getattr(self,'stable_prefix',False):
            previous=[w for w in state.get('hypothesis',[]) if (w[0]+w[1])/2>state['committed']]
            stable=[]
            for current,prior in zip(eligible,previous):
                if current[2].strip().casefold()!=prior[2].strip().casefold() or abs(current[0]-prior[0])>600: break
                stable.append(current)
            eligible=stable
        state['hypothesis']=words
        text = ''.join(w[2] for w in eligible).strip()
        events = []
        if text and (final or rollover or text != state['last']):
            events.append({'type': 'transcript.final' if final or rollover else 'transcript.partial',
                           'channel': channel, 'text': text,
                           't_start_ms': max(state['committed'], eligible[0][0]),
                           't_end_ms': eligible[-1][1],
                           '_telemetry':{'whisper_decode_ms':decode_ms,'whisper_decode_rtf':decode_ms/(len(audio)/16)}})
            state['last'] = text
        if rollover and getattr(self,'stable_prefix',False) and not eligible:
            # Keep the unconfirmed context for another decode, up to a hard bound.
            partial=''.join(w[2] for w in uncommitted).strip()
            if partial and partial!=state['last']:
                events.append({'type':'transcript.partial','channel':channel,'text':partial,'t_start_ms':uncommitted[0][0],'t_end_ms':uncommitted[-1][1],
                               '_telemetry':{'whisper_decode_ms':decode_ms,'whisper_decode_rtf':decode_ms/(len(audio)/16)}})
                state['last']=partial
            state['decoded']=len(state['pcm'])/32000
            if state['decoded']>=12:
                events.append({'type':'asr.status','state':'degraded','reason':'Whisper hypotheses did not stabilize; this transcript interval may be incomplete. Audio remains saved.'})
                trim=max(0,len(state['pcm'])-3*32000); trim-=trim%2
                del state['pcm'][:trim]; state['start']+=trim//32
                state['committed']=max(state['committed'],state['start'])
                state['decoded']=len(state['pcm'])/32000; state['hypothesis']=[]; state['last']=''
            return events
        if rollover:
            # Advance to the last emitted word, not the arbitrary window boundary.
            if eligible:
                state['committed'] = eligible[-1][1]
            trim_target=min(cutoff-1000,state['committed']-1000) if getattr(self,'stable_prefix',False) else cutoff-1000
            trim_ms = max(0, trim_target - state['start'])
            trim_bytes = min(len(state['pcm']), int(trim_ms * 32) // 2 * 2)
            del state['pcm'][:trim_bytes]
            state['start'] += trim_bytes // 32
            state['decoded'] = len(state['pcm']) / 32000
            state['last'] = ''
            if getattr(self,'stable_prefix',False) and len(state['pcm'])>=12*32000:
                events.append({'type':'asr.status','state':'degraded','reason':'Whisper could not stabilize the full context; this transcript interval may be incomplete. Audio remains saved.'})
                trim=len(state['pcm'])-3*32000; trim-=trim%2
                del state['pcm'][:trim]; state['start']+=trim//32
                state['committed']=max(state['committed'],state['start'])
                state['decoded']=len(state['pcm'])/32000; state['hypothesis']=[]
        if final:
            self.buffers.pop(channel)
        return events

    def accept(self, channel, pcm, capture_ms=0):
        state = self.buffers.setdefault(channel, {'pcm':bytearray(), 'start':capture_ms, 'end':capture_ms, 'last':'', 'decoded':0, 'committed':capture_ms})
        # Millisecond rounding permits a 1 ms discrepancy. Do not concatenate
        # discontinuous capture into a window with misleading word timestamps.
        events = []
        if state['pcm'] and capture_ms < state['end'] - 2:
            return [{'type':'asr.status','state':'degraded','reason':'Overlapping or out-of-order audio was excluded from live transcription. Saved audio remains available for refinement.'}]
        if state['pcm'] and capture_ms > state['end'] + 2:
            events.extend(self._decode(channel, True))
            events.append({'type':'asr.status','state':'degraded','reason':'Capture discontinuity; live transcript coverage may be incomplete. Audio remains saved.'})
            state = self.buffers.setdefault(channel, {'pcm':bytearray(), 'start':capture_ms, 'end':capture_ms, 'last':'', 'decoded':0, 'committed':capture_ms})
        state['pcm'].extend(pcm)
        state['end'] = capture_ms + len(pcm) // 32
        duration = len(state['pcm']) / 32000
        if duration >= 8 and (not getattr(self,'stable_prefix',False) or duration-state['decoded']>=min(self.update_seconds,1) or duration>=12):
            events.extend(self._decode(channel, False, rollover=True))
        elif duration - state['decoded'] >= self.update_seconds:
            state['decoded'] = duration
            events.extend(self._decode(channel, False))
        return events

    def flush(self):
        events = []
        for channel in list(self.buffers):
            events.extend(self._decode(channel, True))
        return events


def _run(inbox, outbox, model_dir, vocabulary, update_seconds, language):
    try:
        engine = WhisperStreaming(model_dir, vocabulary, update_seconds, language)
        reported = {}
        def report_languages():
            for channel, item in engine.detected_languages.items():
                if reported.get(channel) != item:
                    outbox.put({'type':'asr.language','channel':channel,**item})
                    reported[channel]=dict(item)
        outbox.put({'type':'asr.status', 'state':'ready', 'engine':'whisper-cuda'})
        while True:
            item = inbox.get()
            if item is None:
                break
            frame,enqueued=item
            queue_ms=(time.monotonic()-enqueued)*1000
            for event in engine.accept(frame.channel, frame.pcm, frame.capture_ms):
                event.setdefault('_telemetry',{})['worker_queue_ms']=queue_ms
                outbox.put(event)
            report_languages()
        for event in engine.flush(): outbox.put(event)
        report_languages()
    except Exception as exc:
        outbox.put({'type':'asr.status', 'state':'unavailable', 'reason':str(exc)[:300]})
    finally:
        outbox.put({'type':'asr.done'})


class WhisperProcessWorker:
    def __init__(self, model_dir, vocabulary=None, update_seconds=None, language='en'):
        ctx = mp.get_context('spawn')
        self.inbox = ctx.Queue(maxsize=300)
        self.outbox = ctx.Queue()
        self.thread = ctx.Process(target=_run, args=(self.inbox, self.outbox, str(model_dir), vocabulary, update_seconds, language), daemon=True)
        self.thread.start()

    def push(self, frame):
        if not self.thread.is_alive(): return False
        try:
            self.inbox.put_nowait((frame,time.monotonic()))
            return True
        except queue.Full:
            return False

    def finish(self):
        try:
            self.inbox.put_nowait(None)
            return True
        except queue.Full:
            return False

    def close(self):
        if self.thread.is_alive():
            raise RuntimeError('Cannot close queues while speech worker is alive.')
        for channel in (self.inbox,self.outbox):
            channel.cancel_join_thread()
            channel.close()
