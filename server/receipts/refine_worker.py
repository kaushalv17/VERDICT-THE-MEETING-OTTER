"""Isolated local-only Whisper refinement over the persisted per-channel WAV view."""
import json
import os
import sys
import tempfile
import subprocess
from pathlib import Path

import psutil
from .asr import commit_headroom
from .playback import audio_length, wav_chunks
from .store import FrameStore

CUDA_DLLS = ('cublas64_12.dll', 'cublasLt64_12.dll', 'cudnn64_9.dll',
             'cudnn_adv64_9.dll', 'cudnn_cnn64_9.dll', 'cudnn_engines_precompiled64_9.dll',
             'cudnn_engines_runtime_compiled64_9.dll', 'cudnn_graph64_9.dll',
             'cudnn_heuristic64_9.dll', 'cudnn_ops64_9.dll')
_dll_handles = []


def configure_cuda(directory: Path):
    directory = directory.resolve()
    missing = [name for name in CUDA_DLLS if not (directory / name).is_file()]
    if missing:
        raise RuntimeError(f'CUDA runtime missing in {directory}: {", ".join(missing)}. Audio remains saved.')
    if not hasattr(os, 'add_dll_directory'):
        raise RuntimeError('Project-local CUDA runtime registration requires Windows.')
    os.environ['PATH'] = str(directory) + os.pathsep + os.environ.get('PATH', '')
    os.environ['VERDICT_CUDA_DLL_DIR'] = str(directory)
    _dll_handles.append(os.add_dll_directory(str(directory)))


def admit(backend: str):
    # Provisional conservative budgets, not observed integrated peaks.
    budget = int(os.environ.get('VERDICT_WHISPER_BUDGET_MIB', '1800' if backend == 'cpu' else '1024'))
    reserve = int(os.environ.get('VERDICT_OS_RESERVE_MIB', '512'))
    available, commit = psutil.virtual_memory().available, commit_headroom()
    profile = os.environ.get('VERDICT_MEMORY_PROFILE', 'standard').strip().lower()
    if profile not in ('standard', 'low-memory'):
        raise RuntimeError('VERDICT_MEMORY_PROFILE must be standard or low-memory. Audio remains saved.')
    commit_required = budget + reserve
    # The opt-in profile changes only the default CUDA system-RAM admission.
    ram_required = 1000 if profile == 'low-memory' and backend == 'cuda' and 'VERDICT_WHISPER_BUDGET_MIB' not in os.environ and 'VERDICT_OS_RESERVE_MIB' not in os.environ else commit_required
    if available < ram_required * 1048576 or commit < commit_required * 1048576:
        raise RuntimeError(f'Whisper admission denied ({profile}): {available // 1048576} MiB free RAM, {commit // 1048576} MiB commit headroom; need {ram_required} MiB RAM and {commit_required} MiB commit headroom. Audio remains saved; free memory and retry.')
    if backend == 'cuda':
        try:
            result = subprocess.run(['nvidia-smi', '--query-gpu=memory.free', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=10, check=True)
            free = int(result.stdout.strip().splitlines()[0].strip())
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
            raise RuntimeError('Cannot measure free GPU memory; refinement denied. Audio remains saved.') from exc
        needed = int(os.environ.get('VERDICT_WHISPER_VRAM_MIB', '2048'))
        if free < needed:
            raise RuntimeError(f'Refinement admission denied: {free} MiB GPU memory free; need {needed} MiB. Audio remains saved.')


def run(db_path: Path, session: str, model: Path):
    required_files = ('model.bin', 'config.json', 'tokenizer.json')
    if not all((model / name).is_file() for name in required_files):
        raise RuntimeError('Whisper Small model is not installed locally; see docs/ASR_BENCHMARK.md.')
    backend = os.environ.get('VERDICT_WHISPER_DEVICE', 'cuda').lower()
    if backend not in ('cuda', 'cpu'):
        raise RuntimeError('VERDICT_WHISPER_DEVICE must be cuda or cpu.')
    if backend == 'cuda':
        configure_cuda(Path(os.environ.get('VERDICT_CUDA_DLL_DIR', Path(__file__).resolve().parents[2] / 'runtime' / 'cuda12')))
    admit(backend)
    from faster_whisper import WhisperModel
    engine = WhisperModel(str(model), device=backend, compute_type='int8_float16' if backend == 'cuda' else 'int8', local_files_only=True, cpu_threads=2)
    store = FrameStore(db_path)
    try:
        language_row=store.db.execute('SELECT selected,detected_json FROM speech_languages WHERE session_id=?',(session,)).fetchone()
        selected=language_row[0] if language_row else 'en'
        detected=json.loads(language_row[1]) if language_row else {}
        channels = [r[0] for r in store.db.execute('SELECT DISTINCT channel FROM frames WHERE session_id=? ORDER BY channel', (session,))]
        lines = []
        with tempfile.TemporaryDirectory(prefix='verdict-refine-') as temp:
            for channel in channels:
                total = audio_length(store.db, session, channel)
                path = Path(temp) / f'{channel}.wav'
                with path.open('wb') as out:
                    for chunk in wav_chunks(db_path, session, channel, total):
                        out.write(chunk)
                segments, info = engine.transcribe(str(path), language=None if selected=='auto' else selected, beam_size=3, vad_filter=False, condition_on_previous_text=True, initial_prompt=os.environ.get('VERDICT_ASR_VOCABULARY', '')[:1000] or None)
                if selected=='auto' and getattr(info,'language',None):
                    detected[str(channel)]={'language':info.language,'probability':getattr(info,'language_probability',None),'source':'refinement'}
                for segment in segments:
                    if segment.text.strip():
                        lines.append({'channel': channel, 'start_ms': round(segment.start * 1000), 'end_ms': round(segment.end * 1000), 'text': segment.text.strip()})
        if not lines:
            raise RuntimeError('Refinement returned no speech; the live transcript is retained.')
        if language_row and selected=='auto':
            with store.db:
                store.db.execute('UPDATE speech_languages SET detected_json=? WHERE session_id=?',(json.dumps(detected),session))
        return sorted(lines, key=lambda x: (x['start_ms'], x['channel']))
    finally:
        store.close()


if __name__ == '__main__':
    try:
        print(json.dumps(run(Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]).resolve()), ensure_ascii=False))
    except Exception as exc:
        print(str(exc)[:500], file=sys.stderr)
        sys.exit(1)
