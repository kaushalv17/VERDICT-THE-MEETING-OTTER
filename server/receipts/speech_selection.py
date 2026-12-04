"""Start one recognition worker at a time; model admission remains inside each worker."""
import asyncio
import queue
import time


async def _stop(worker):
    """Request shutdown and wait; process workers may be terminated, threads may not."""
    try:
        worker.finish()
    except (OSError, ValueError):
        pass
    await asyncio.to_thread(worker.thread.join, 2)
    if worker.thread.is_alive() and callable(getattr(worker.thread, 'terminate', None)):
        worker.thread.terminate()
        await asyncio.to_thread(worker.thread.join, 5)
    stopped=not worker.thread.is_alive()
    if stopped and callable(getattr(worker,'close',None)):
        worker.close()
    return stopped


async def _start(factory, timeout):
    try:
        worker = factory()
    except Exception as exc:
        return None, None, str(exc)[:300], True
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                event = worker.outbox.get_nowait()
            except queue.Empty:
                if not worker.thread.is_alive():
                    # Multiprocessing queue delivery can lag process termination.
                    await asyncio.sleep(.1)
                    try: event = worker.outbox.get_nowait()
                    except queue.Empty: return worker, None, 'Speech worker exited during initialization.', await _stop(worker)
                else:
                    await asyncio.sleep(.05)
                    continue
            if event.get('type') == 'asr.status' and event.get('state') == 'ready':
                return worker, event.get('engine'), None, True
            if event.get('type') == 'asr.status' and event.get('state') in ('unavailable', 'failed'):
                return worker, None, str(event.get('reason') or 'Speech initialization failed.')[:300], await _stop(worker)
            if event.get('type') == 'asr.done':
                return worker, None, 'Speech worker exited during initialization.', await _stop(worker)
        return worker, None, 'Speech initialization timed out.', await _stop(worker)
    except asyncio.CancelledError:
        await asyncio.shield(_stop(worker))
        raise


async def choose(requested, allow_cpu_fallback, whisper, zipformer, timeout=60, deepgram=None):
    """Return worker, actual engine and explicit failures. Never overlap workers."""
    failures=[]
    candidates=[requested] + (['zipformer'] if requested in ('whisper','deepgram') and allow_cpu_fallback else [])
    last_worker=None
    for name in candidates:
        worker, engine, error, stopped = await _start({'whisper':whisper,'zipformer':zipformer,'deepgram':deepgram}[name], timeout)
        last_worker=worker
        if error is None:
            return worker, engine, failures
        failures.append({'engine':name, 'reason':error})
        if not stopped:
            failures.append({'engine':name, 'reason':'Worker did not stop; fallback was not started.'})
            break
    return last_worker, None, failures
