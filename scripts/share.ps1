param([string]$LanAddress)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot '.venv311\Scripts\python.exe') -PathType Leaf)) { throw 'Project Python is missing. See README.md for setup; no installation is automatic.' }
$bindAddress = '127.0.0.1'
if ($LanAddress) {
    $ip = [System.Net.IPAddress]::None
    if (-not [System.Net.IPAddress]::TryParse($LanAddress, [ref]$ip) -or $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) { throw 'Specify a private IPv4 address assigned to this computer.' }
    $octets = $ip.GetAddressBytes()
    $isPrivate = ($octets[0] -eq 10) -or ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) -or ($octets[0] -eq 192 -and $octets[1] -eq 168)
    if (-not $isPrivate) { throw 'The LAN listener accepts only RFC1918 private IPv4 addresses.' }
    $assigned = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip.ToString() -ErrorAction SilentlyContinue
    if (-not $assigned) { throw 'That IPv4 address is not assigned to this computer.' }
    $bindAddress = $ip.ToString()
    Write-Host "Read-only sharing is listening on $bindAddress. Links and content are unencrypted on this local network."
}
$env:PYTHONPATH = Join-Path $projectRoot 'server'
Write-Host "Starting read-only sharing on ${bindAddress}:8765 (Ctrl+C to stop). If the port is in use, resolve the listener conflict."
& (Join-Path $projectRoot '.venv311\Scripts\python.exe') -m uvicorn receipts.sharing:app --host $bindAddress --port 8765 --no-access-log
