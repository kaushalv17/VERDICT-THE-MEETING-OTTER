param([string]$LanAddress,[string]$CertFile,[string]$KeyFile)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv311\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Project Python is missing.' }
$bindAddress = '127.0.0.1'
if ($LanAddress) {
    $ip = [System.Net.IPAddress]::None
    if (-not [System.Net.IPAddress]::TryParse($LanAddress,[ref]$ip) -or $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) { throw 'Specify an assigned private IPv4 address.' }
    $octets=$ip.GetAddressBytes()
    if (-not (($octets[0] -eq 10) -or ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) -or ($octets[0] -eq 192 -and $octets[1] -eq 168))) { throw 'Only private IPv4 addresses are supported.' }
    if (-not (Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip.ToString() -ErrorAction SilentlyContinue)) { throw 'That IPv4 address is not assigned to this computer.' }
    $bindAddress=$ip.ToString()
    if (-not $CertFile) { Write-Warning 'Companion LAN HTTP is unencrypted. Use only non-sensitive demonstration content on a trusted network. This is not a secure transport.' }
}
$env:PYTHONPATH=Join-Path $projectRoot 'server'
$verdictTlsArgs=@()
$scheme='http'
if ($CertFile -or $KeyFile) {
    if (-not $CertFile -or -not $KeyFile -or -not (Test-Path -LiteralPath $CertFile -PathType Leaf) -or -not (Test-Path -LiteralPath $KeyFile -PathType Leaf)) { throw 'Both existing TLS certificate and key files are required.' }
    $verdictTlsArgs=@('--ssl-certfile',$CertFile,'--ssl-keyfile',$KeyFile)
    $scheme='https'
}
Write-Host "Companion: ${scheme}://${bindAddress}:8766/ (Ctrl+C to stop). Use this actual address when creating invitations."
& $python -m uvicorn receipts.companion:app --host $bindAddress --port 8766 --no-access-log --limit-concurrency 32 --backlog 64 @verdictTlsArgs
