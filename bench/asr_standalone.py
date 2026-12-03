"""Measure real local ASR on one WAV, without starting a web server.

The engine enforces its normal RAM guard. Output is written only after a
completed run. Lag is a partial-hypothesis proxy, not per-word display lag.
"""
import argparse
import json
import platform
import sys
import threading
import time
import wave
from datetime import datetime, timezone
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
from receipts.asr import SherpaStreaming


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--wav', type=Path, default=ROOT / 'models/sherpa-onnx-streaming-zipformer-en-2023-06-26/test_wavs/0.wav')
    parser.add_argument('--reference', help='Optional reference sentence for WER')
    args = parser.parse_args()
    available = psutil.virtual_memory().available
    model = ROOT / 'models/sherpa-onnx-streaming-zipformer-en-2023-06-26'
    if available < 1200 * 1024 * 1024:
        raise SystemExit(f'ASR memory guard: {available} bytes available; minimum 1258291200. No inference was run.')
    process = psutil.Process()
    peak = [process.memory_info().rss]
    finished = threading.Event()
    def sample():
        while not finished.wait(.1):
            peak[0] = max(peak[0], process.memory_info().rss)
    monitor = threading.Thread(target=sample, daemon=True)
    monitor.start()
    try:
        load_start = time.perf_counter()
        engine = SherpaStreaming(model)
        load_seconds = time.perf_counter() - load_start
        events, decode_seconds = [], 0.0
        with wave.open(str(args.wav), 'rb') as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
                raise SystemExit('Input must be 16 kHz mono PCM16 WAV.')
            samples = 0
            started = time.perf_counter()
            while chunk := wav.readframes(1600):
                target = started + samples / 16000
                time.sleep(max(0, target - time.perf_counter()))
                t0 = time.perf_counter()
                emitted = engine.accept(0, chunk, samples * 1000 // 16000)
                decode_seconds += time.perf_counter() - t0
                events.extend(emitted)
                samples += len(chunk) // 2
            time.sleep(max(0, started + samples / 16000 - time.perf_counter()))
            t0 = time.perf_counter()
            events.extend(engine.flush())
            decode_seconds += time.perf_counter() - t0
            elapsed = time.perf_counter() - started
        text = ' '.join(e['text'] for e in events if e['type'] == 'transcript.final')
        if not text:
            raise SystemExit('No final transcript returned; no result file was written.')
        report = {'timestamp_utc': datetime.now(timezone.utc).isoformat(), 'platform': platform.platform(),
                  'processor': platform.processor(), 'model': model.name, 'device': 'cpu',
                  'input_name': args.wav.name, 'input_type': 'user-selected sample; not necessarily real meeting speech',
                  'audio_seconds': samples / 16000, 'wall_seconds': elapsed, 'model_load_seconds': load_seconds,
                  'decode_seconds': decode_seconds, 'decode_rtf': decode_seconds / (samples / 16000),
                  'ram_available_start_bytes': available, 'process_peak_rss_bytes': peak[0],
                  'partial_count': sum(e['type'] == 'transcript.partial' for e in events),
                  'final_count': sum(e['type'] == 'transcript.final' for e in events),
                  'word_first_appearance_lag': None, 'word_lag_note': 'not measured; no timed partial words or browser paint',
                  'wer': None}
        if args.reference:
            from jiwer import wer
            from jiwer import Compose, ToLowerCase, RemovePunctuation, RemoveMultipleSpaces, Strip, ReduceToListOfListOfWords
            transform = Compose([ToLowerCase(), RemovePunctuation(), RemoveMultipleSpaces(), Strip(), ReduceToListOfListOfWords()])
            report['wer'] = wer(args.reference, text, reference_transform=transform, hypothesis_transform=transform)
        results = ROOT / 'bench/results'
        results.mkdir(parents=True, exist_ok=True)
        path = results / f"asr_standalone_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.json"
        path.write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
        print(f'Result: {path}')
    finally:
        finished.set()
        monitor.join(timeout=1)


if __name__ == '__main__':
    main()
