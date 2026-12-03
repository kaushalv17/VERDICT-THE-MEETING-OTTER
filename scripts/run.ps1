$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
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
& .\.venv311\Scripts\python.exe -m uvicorn receipts.app:app --host 127.0.0.1 --port 8000 --no-access-log
