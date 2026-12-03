"""Replay a 16 kHz mono PCM16 WAV over the actual loopback gateway, paced at 1x.

Requires a running server and enough available memory for the real ASR worker.
Reports event counts and elapsed time, not word latency or accuracy.
"""
import asyncio
import json
import struct
import sys
import time
import wave
import httpx
import psutil
import websockets


async def main(path):
    available = psutil.virtual_memory().available
    with wave.open(path, 'rb') as source:
        if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (16000, 1, 2):
            raise SystemExit('Expected 16 kHz mono PCM16 WAV.')
        async with httpx.AsyncClient(trust_env=False) as client:
            token = (await client.get('http://127.0.0.1:8000/api/bootstrap')).json()['token']
        async with websockets.connect('ws://127.0.0.1:8000/ws/record',
                                      origin='http://127.0.0.1:8000',
                                      subprotocols=['verdict.' + token], proxy=None) as ws:
            await ws.send(json.dumps({'type': 'start', 'proto': 1, 'consent': True,
                                      'sample_rate': 16000, 'channels': ['mic'],
                                      'title': 'Replay test'}))
            ready = json.loads(await ws.recv())
            if ready['type'] != 'ready':
                raise RuntimeError('Gateway rejected replay')
            start = time.monotonic()
            count, samples = 0, 0
            metrics = {'partial_events': 0, 'final_events': 0, 'acked_frames': 0, 'asr_state': 'starting'}
            async def receiver():
                async for raw in ws:
                    event = json.loads(raw)
                    kind = event['type']
                    if kind == 'transcript.partial': metrics['partial_events'] += 1
                    if kind == 'transcript.final': metrics['final_events'] += 1
                    if kind == 'ack': metrics['acked_frames'] += 1
                    if kind == 'asr.status': metrics['asr_state'] = event['state']
                    if kind == 'stopped':
                        metrics['stop_state'] = event['transcription']
                        return
            receive_task = asyncio.create_task(receiver())
            while chunk := source.readframes(1600):
                await asyncio.sleep(max(0, start + samples / 16000 - time.monotonic()))
                await ws.send(struct.pack('<BII', 0, count, samples * 1000 // 16000) + chunk)
                samples += len(chunk) // 2
                count += 1
            await asyncio.sleep(max(0, start + samples / 16000 - time.monotonic()))
            while metrics['acked_frames'] < count and not receive_task.done():
                await asyncio.sleep(.05)
            await ws.send(json.dumps({'type': 'stop'}))
            await asyncio.wait_for(receive_task, 20)
            metrics.update({'sent_frames': count, 'audio_seconds': samples / 16000,
                            'elapsed_seconds': time.monotonic() - start, 'ram_free_at_start_bytes': available})
            print(json.dumps(metrics, indent=2))
            if metrics['asr_state'] != 'ready' or metrics['final_events'] < 1 or metrics['acked_frames'] != count:
                raise SystemExit('Replay incomplete; inspect ASR availability and coverage.')


if __name__ == '__main__':
    if len(sys.argv) != 2: raise SystemExit('Usage: python bench/replay.py PATH_TO_WAV')
    asyncio.run(main(sys.argv[1]))
