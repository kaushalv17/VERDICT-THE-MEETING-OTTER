$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& .\.venv311\Scripts\python.exe -m pytest server\tests -q -p no:cacheprovider
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& node --test apps/web/framing.test.mjs apps/frontend/recording.test.mjs apps/frontend/proposalState.test.mjs apps/frontend/companionSession.test.mjs
exit $LASTEXITCODE
