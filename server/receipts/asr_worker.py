"""Bounded background inference. Audio remains in the durable journal on overload."""
import queue
import threading
from pathlib import Path
from .asr import SherpaStreaming

_INFERENCE_LOCK = threading.Lock()


class ASRWorker:
    def __init__(self, model_dir: Path, factory=SherpaStreaming):
        self.inbox = queue.Queue(maxsize=300)
        self.outbox = queue.Queue()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(model_dir, factory), daemon=True)
        self.thread.start()

    def _run(self, model_dir, factory):
        acquired = _INFERENCE_LOCK.acquire(blocking=False)
        try:
            if not acquired:
                raise RuntimeError('Another speech engine is already active')
            engine = factory(model_dir)
            self.outbox.put({'type': 'asr.status', 'state': 'ready', 'engine': 'zipformer'})
            while not self.stopping.is_set() or not self.inbox.empty():
                try:
                    item = self.inbox.get(timeout=.1)
                except queue.Empty:
                    continue
                for event in engine.accept(item.channel, item.pcm, item.capture_ms):
                    self.outbox.put(event)
            for event in engine.flush():
                self.outbox.put(event)
        except Exception as exc:
            self.outbox.put({'type': 'asr.status', 'state': 'unavailable', 'reason': str(exc)[:300]})
        finally:
            if acquired:
                _INFERENCE_LOCK.release()
            self.outbox.put({'type': 'asr.done'})

    def push(self, frame):
        try:
            self.inbox.put_nowait(frame)
            return True
        except queue.Full:
            return False

    def finish(self):
        self.stopping.set()
        return True
