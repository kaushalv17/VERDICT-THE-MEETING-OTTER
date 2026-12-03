"""Streaming CPU speech adapter.

Loading is explicit and guarded because the host has little free RAM. This
module performs no downloads and does not manufacture speech hypotheses.
"""
from pathlib import Path

import os
import ctypes
import psutil


def commit_headroom():
    """Windows system commit limit minus committed bytes, not pagefile free."""
    if os.name != "nt":
        raise RuntimeError("ASR admission requires a supported commit measurement")
    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("total_phys", "avail_phys", "total_page", "avail_page", "total_virtual", "avail_virtual", "avail_extended")]
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise RuntimeError("Unable to measure system commit headroom")
    return status.avail_page



class SherpaStreaming:
    def __init__(self, model_dir: Path, *, minimum_available_bytes: int | None = None):
        suffix = 'epoch-99-avg-1-chunk-16-left-128'
        files = {
            'tokens': model_dir / 'tokens.txt',
            'encoder': model_dir / f'encoder-{suffix}.int8.onnx',
            'decoder': model_dir / f'decoder-{suffix}.onnx',
            'joiner': model_dir / f'joiner-{suffix}.int8.onnx',
        }
        missing = [p.name for p in files.values() if not p.is_file()]
        if missing:
            raise FileNotFoundError('Missing model files: ' + ', '.join(missing))
        # Budget includes native startup beyond the sampled 175 MiB standalone
        # peak, plus OS/application headroom. Environment overrides are MiB.
        startup = int(os.environ.get('VERDICT_ASR_STARTUP_MIB', '320')) * 1024**2
        reserve = int(os.environ.get('VERDICT_OS_RESERVE_MIB', '512')) * 1024**2
        commit_reserve = int(os.environ.get('VERDICT_COMMIT_RESERVE_MIB', '512')) * 1024**2
        available = psutil.virtual_memory().available
        required = minimum_available_bytes if minimum_available_bytes is not None else startup + reserve
        commit_free = commit_headroom()
        if available < required or commit_free < startup + commit_reserve:
            raise RuntimeError(f'ASR admission denied: available RAM {available // 1024**2} MiB '
                               f'(need {required // 1024**2}); commit headroom {commit_free // 1024**2} MiB '
                               f'(need {(startup + commit_reserve) // 1024**2}). Audio remains saved.')
        import sherpa_onnx
        self.recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            **{key: str(value) for key, value in files.items()},
            num_threads=2, sample_rate=16000, provider='cpu', enable_endpoint_detection=True,
        )
        self.streams = {}
        self.last_text = {}
        self.start_ms = {}
        self.end_ms = {}

    def accept(self, channel: int, pcm: bytes, capture_ms: int = 0) -> list[dict]:
        import numpy as np
        if channel not in (0, 1) or not pcm or len(pcm) % 2:
            raise ValueError('Invalid audio')
        if channel not in self.streams:
            self.streams[channel] = self.recognizer.create_stream()
        self.start_ms.setdefault(channel, capture_ms)
        self.end_ms[channel] = capture_ms + len(pcm) // 32
        stream = self.streams[channel]
        stream.accept_waveform(16000, np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768.0)
        while self.recognizer.is_ready(stream):
            self.recognizer.decode_stream(stream)
        text = self.recognizer.get_result(stream).strip()
        endpoint = self.recognizer.is_endpoint(stream)
        events = []
        if text and (text != self.last_text.get(channel) or endpoint):
            events.append({'type': 'transcript.final' if endpoint else 'transcript.partial',
                           'channel': channel, 'text': text, 't_start_ms': self.start_ms[channel],
                           't_end_ms': self.end_ms[channel]})
            self.last_text[channel] = text
        if endpoint:
            self.recognizer.reset(stream)
            self.last_text.pop(channel, None)
            self.start_ms.pop(channel, None)
        return events

    def flush(self) -> list[dict]:
        events = []
        for channel, stream in self.streams.items():
            stream.input_finished()
            while self.recognizer.is_ready(stream):
                self.recognizer.decode_stream(stream)
            text = self.recognizer.get_result(stream).strip()
            if text:
                events.append({'type': 'transcript.final', 'channel': channel, 'text': text,
                               't_start_ms': self.start_ms.get(channel, self.end_ms.get(channel, 0)),
                               't_end_ms': self.end_ms.get(channel, 0)})
        return events
