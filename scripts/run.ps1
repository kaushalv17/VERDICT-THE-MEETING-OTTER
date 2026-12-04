$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path -LiteralPath '.\.venv311\Scripts\python.exe' -PathType Leaf)) { throw 'Project Python is missing. Create .venv311 with Python 3.11 and install the documented dependencies; no installation is automatic.' }
if (-not (Test-Path -LiteralPath 'apps\frontend\dist\index.html' -PathType Leaf)) { Write-Warning 'Frontend build missing. Run npm run build --prefix apps/frontend -- --configLoader runner; the legacy studio may be served instead.' }
Write-Host 'Starting the local admin service at http://127.0.0.1:8000/ (Ctrl+C to stop). If the port is in use, stop the other listener or resolve the conflict.'
$cudaDir = Join-Path (Get-Location) 'runtime\cuda12'
if (Test-Path -LiteralPath $cudaDir -PathType Container) {
    $env:VERDICT_CUDA_DLL_DIR = $cudaDir
    $env:Path = "$cudaDir;$env:Path"
}
$verdictToolDirs = @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Ollama'),
    (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links')
)
foreach ($toolDir in $verdictToolDirs) {
    if (Test-Path -LiteralPath $toolDir) { $env:Path = "$toolDir;$env:Path" }
}
$env:PYTHONPATH = Join-Path (Get-Location) 'server'
if ($env:VERDICT_MEMORY_PROFILE -eq 'low-memory') {
    Write-Warning 'Low-memory Whisper profile: 1000 MiB available RAM required; memory pressure may cause slower processing or allocation failure. Audio remains saved. Commit and GPU safeguards still apply.'
}
& .\.venv311\Scripts\python.exe -m uvicorn receipts.app:app --host 127.0.0.1 --port 8000 --no-access-log
