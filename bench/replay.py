"""Replay a 16 kHz mono PCM16 WAV over the actual loopback gateway, paced at 1x.

Requires a running server and enough available memory for the real ASR worker.
Reports monotonic replay-position lag and ACK round trips; it does not measure
microphone capture, browser presentation, word stabilization or accuracy.
"""
import asyncio
import json
import struct
import sys
import time
import wave
import math
import httpx
import psutil
import websockets


def summarize(values):
    values=sorted(values); n=len(values)
    if not n: return None
    return {'count':n,'median_ms':(values[(n-1)//2]+values[n//2])/2,
            'p95_ms':values[math.ceil(n*.95)-1] if n>=20 else None,'max_ms':values[-1]}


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
            sent_at={}; ack_lag=[]; partial_lag=[]; final_lag=[]; max_unacked=0
            async def receiver():
                async for raw in ws:
                    event = json.loads(raw)
                    kind = event['type']
                    if kind == 'transcript.partial': metrics['partial_events'] += 1
                    if kind == 'transcript.final': metrics['final_events'] += 1
                    if kind == 'ack': metrics['acked_frames'] += 1
                    if kind == 'ack' and event.get('sequence') in sent_at:
                        ack_lag.append((time.monotonic()-sent_at.pop(event['sequence']))*1000)
                    if kind in ('transcript.partial','transcript.final') and event.get('text') and isinstance(event.get('t_end_ms'),(int,float)):
                        lag=(time.monotonic()-start)*1000-event['t_end_ms']
                        if lag>=0: (partial_lag if kind=='transcript.partial' else final_lag).append(lag)
                    if kind == 'asr.status': metrics['asr_state'] = event['state']
                    if kind == 'stopped':
                        metrics['stop_state'] = event['transcription']
                        return
            receive_task = asyncio.create_task(receiver())
            while chunk := source.readframes(1600):
                await asyncio.sleep(max(0, start + samples / 16000 - time.monotonic()))
                sent_at[count]=time.monotonic()
                max_unacked=max(max_unacked,len(sent_at))
                await ws.send(struct.pack('<BII', 0, count, samples * 1000 // 16000) + chunk)
                samples += len(chunk) // 2
                count += 1
            await asyncio.sleep(max(0, start + samples / 16000 - time.monotonic()))
            ack_deadline=time.monotonic()+10
            while metrics['acked_frames'] < count and not receive_task.done() and time.monotonic()<ack_deadline:
                await asyncio.sleep(.05)
            if metrics['acked_frames'] < count:
                receive_task.cancel()
                raise RuntimeError('Timed out waiting for audio acknowledgements; replay incomplete.')
            await ws.send(json.dumps({'type': 'stop'}))
            await asyncio.wait_for(receive_task, 20)
            metrics.update({'sent_frames': count, 'audio_seconds': samples / 16000,
                            'elapsed_seconds': time.monotonic() - start, 'ram_free_at_start_bytes': available,
                            'ack_round_trip':summarize(ack_lag),'partial_replay_position_lag':summarize(partial_lag),
                            'final_replay_position_lag':summarize(final_lag),
                            'peak_unacknowledged_frames':max_unacked,'input_gaps':'none in sequential WAV input',
                            'decoder_real_time_factor':'unavailable in this replay client',
                            'timing_scope':'paced WAV replay to gateway receipt; excludes microphone and browser display'})
            print(json.dumps(metrics, indent=2))
            if metrics['asr_state'] != 'ready' or metrics['final_events'] < 1 or metrics['acked_frames'] != count:
                raise SystemExit('Replay incomplete; inspect ASR availability and coverage.')


if __name__ == '__main__':
    if len(sys.argv) != 2: raise SystemExit('Usage: python bench/replay.py PATH_TO_WAV')
    asyncio.run(main(sys.argv[1]))
