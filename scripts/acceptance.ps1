param([switch]$RunInference)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$blocked = $false
$failed = $false
function Show-Check([string]$State,[string]$Message) { Write-Host ("{0}: {1}" -f $State,$Message) }
$python = Join-Path (Get-Location) '.venv311\Scripts\python.exe'
if (Test-Path -LiteralPath $python -PathType Leaf) {
    & $python -c "import fastapi, httpx, numpy, sherpa_onnx; print('Python dependencies importable')"
    if ($LASTEXITCODE -eq 0) { Show-Check 'PASS' 'Python runtime and core packages' } else { Show-Check 'FAIL' 'Python packages unavailable'; $failed = $true }
} else { Show-Check 'BLOCKED' 'Project Python .venv311 is missing'; $blocked = $true }
if (Get-Command npm -ErrorAction SilentlyContinue) { Show-Check 'PASS' 'npm available' } else { Show-Check 'BLOCKED' 'npm not found'; $blocked = $true }
if ((Test-Path -LiteralPath 'models\faster-whisper-small\model.bin') -and (Test-Path -LiteralPath 'models\sherpa-onnx-streaming-zipformer-en-2023-06-26\tokens.txt')) { Show-Check 'PASS' 'Existing ASR model files found' } else { Show-Check 'BLOCKED' 'One or more ASR model files missing'; $blocked = $true }
if ((Test-Path -LiteralPath 'models\speaker-diarization\model.int8.onnx') -and (Test-Path -LiteralPath 'models\speaker-diarization\3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx')) { Show-Check 'PASS' 'Speaker model files found' } else { Show-Check 'BLOCKED' 'Optional speaker model files absent; see docs\DIARIZATION.md'; $blocked = $true }
try {
    $models = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3
    $configuredModel = if ($env:VERDICT_NOTES_MODEL) { $env:VERDICT_NOTES_MODEL } else { 'qwen3:1.7b' }
    if (@($models.models | Where-Object { $_.name -eq $configuredModel -or $_.model -eq $configuredModel }).Count -gt 0) { Show-Check 'PASS' "Ollama responds and $configuredModel is installed" } else { Show-Check 'BLOCKED' "Ollama responds but $configuredModel is not listed"; $blocked = $true }
} catch { Show-Check 'BLOCKED' 'Local Ollama service unavailable'; $blocked = $true }
if ((Test-Path -LiteralPath $python) -and (Get-Command node -ErrorAction SilentlyContinue)) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
    if ($LASTEXITCODE -eq 0) { Show-Check 'PASS' 'Automated regression checks' } else { Show-Check 'FAIL' 'Automated regression checks'; $failed = $true }
} else { Show-Check 'BLOCKED' 'Automated checks could not run'; $blocked = $true }
if (Get-Command npm -ErrorAction SilentlyContinue) {
    & npm run build --prefix apps/frontend -- --configLoader runner
    if ($LASTEXITCODE -eq 0) { Show-Check 'PASS' 'Frontend production build' } else { Show-Check 'FAIL' 'Frontend production build'; $failed = $true }
}
if ($RunInference) {
    if (Test-Path -LiteralPath $python) {
        & $python bench\semantic_acceptance.py --output data\semantic_acceptance_manual.json
        if ($LASTEXITCODE -eq 0) { Show-Check 'PASS' 'Fixture benchmark automated checks; human adjudication still required' }
        elseif ($LASTEXITCODE -eq 2) { Show-Check 'BLOCKED' 'Fixture benchmark incomplete'; $blocked = $true }
        else { Show-Check 'FAIL' 'Fixture benchmark acceptance not met'; $failed = $true }
    } else { Show-Check 'BLOCKED' 'Inference benchmark cannot run'; $blocked = $true }
} else { Show-Check 'UNTESTED' 'Real inference benchmark omitted; rerun with -RunInference to opt in' }
Show-Check 'UNTESTED' 'Chrome/Edge devices, LAN, two-speaker accuracy, real latency and offline end-to-end require manual acceptance; see docs\FINAL_ACCEPTANCE.md'
if ($failed) { exit 1 }; if ($blocked) { exit 2 }; exit 0
