from types import SimpleNamespace
import pytest
from server.receipts import refine_worker


@pytest.mark.parametrize('profile,ram,allowed', [('standard', 1100, False), ('low-memory', 1100, True), ('low-memory', 999, False), ('standard', 1536, True)])
def test_whisper_profiles_preserve_commit_and_gpu_checks(monkeypatch, profile, ram, allowed):
    monkeypatch.setenv('VERDICT_MEMORY_PROFILE', profile)
    monkeypatch.delenv('VERDICT_WHISPER_BUDGET_MIB', raising=False)
    monkeypatch.delenv('VERDICT_OS_RESERVE_MIB', raising=False)
    monkeypatch.setattr(refine_worker.psutil, 'virtual_memory', lambda: SimpleNamespace(available=ram*1048576))
    monkeypatch.setattr(refine_worker, 'commit_headroom', lambda: 1536*1048576)
    monkeypatch.setattr(refine_worker.subprocess, 'run', lambda *a, **k: SimpleNamespace(stdout='2048'))
    if allowed: refine_worker.admit('cuda')
    else:
        with pytest.raises(RuntimeError): refine_worker.admit('cuda')
    monkeypatch.setattr(refine_worker, 'commit_headroom', lambda: 1535*1048576)
    with pytest.raises(RuntimeError): refine_worker.admit('cuda')
