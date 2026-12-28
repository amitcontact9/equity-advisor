# Is this copy of the Equity Advisor already running on port 8000?
# Exit codes: 0 = this copy and version is running; 1 = nothing on the port;
#             2 = an older or other copy of the Equity Advisor was running and has been stopped;
#             3 = the port is used by another program (left alone).
param([string]$Folder, [string]$Version)
$ErrorActionPreference = 'SilentlyContinue'
$Folder = (Resolve-Path $Folder).Path.TrimEnd('\')
$conn = Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object -First 1
if (-not $conn) { exit 1 }
$info = $null
try { $info = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/version' -TimeoutSec 3 } catch {}
if ($info -and $info.app -eq 'Personal Equity Advisor' -and $info.version -eq $Version -and
    ($info.folder.TrimEnd('\') -ieq $Folder)) { exit 0 }
$isOurs = $false
if ($info -and $info.app -eq 'Personal Equity Advisor') { $isOurs = $true }
else {
  try { $s = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/snapshot' -TimeoutSec 3; if ($s.app -eq 'Personal Equity Advisor') { $isOurs = $true } } catch {}
}
$proc = Get-Process -Id $conn.OwningProcess
if ($isOurs -and $proc -and $proc.ProcessName -match '^(py|pyw|python|pythonw)(\d|\.)*$') {
  Stop-Process -Id $proc.Id -Force
  Start-Sleep -Seconds 2
  exit 2
}
exit 3
