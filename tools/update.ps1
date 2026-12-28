# Auto-update: brings this folder up to the latest app code from GitHub, in a few seconds.
# Only code is replaced. Your data stays: output\, cache\, raw_capture\, watch\, launch-log.txt and
# anything else the repository does not contain are never deleted or overwritten.
# Exit codes: 0 = up to date or updated; 1 = could not check (no internet etc.), app runs as it is.
param([string]$Folder)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'   # makes Invoke-WebRequest much faster in Windows PowerShell
$Repo = 'amitcontact9/equity-advisor'
$Folder = (Resolve-Path $Folder).Path.TrimEnd('\')
$log = Join-Path $Folder 'launch-log.txt'
function Log($m) { Add-Content -Path $log -Value ("[update " + (Get-Date -Format s) + "] " + $m) }
try {
  $local = ''
  if (Test-Path (Join-Path $Folder 'VERSION')) { $local = (Get-Content (Join-Path $Folder 'VERSION') -Raw).Trim() }
  # A git checkout updates with git itself.
  if ((Test-Path (Join-Path $Folder '.git')) -and (Get-Command git -ErrorAction SilentlyContinue)) {
    Push-Location $Folder; git pull --ff-only --quiet 2>&1 | Out-Null; Pop-Location
    Log "git pull done"; exit 0
  }
  $remote = ([string](Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 "https://raw.githubusercontent.com/$Repo/main/VERSION").Content).Trim()
  if (-not $remote -or $remote -eq $local) { exit 0 }
  $tmp = Join-Path $env:TEMP ("equity-advisor-update-" + [guid]::NewGuid().ToString('N'))
  New-Item -ItemType Directory -Path $tmp | Out-Null
  $zip = Join-Path $tmp 'main.zip'
  Invoke-WebRequest -UseBasicParsing -TimeoutSec 60 "https://github.com/$Repo/archive/refs/heads/main.zip" -OutFile $zip
  Expand-Archive -Path $zip -DestinationPath $tmp -Force
  $src = Get-ChildItem -Path $tmp -Directory | Where-Object { $_.Name -like 'equity-advisor-*' } | Select-Object -First 1
  if (-not $src -or -not (Test-Path (Join-Path $src.FullName 'VERSION'))) { throw "unexpected download" }
  $keep = @('output', 'cache', 'raw_capture', 'watch')
  Get-ChildItem -Path $src.FullName -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($src.FullName.Length + 1)
    $top = $rel.Split('\')[0]
    if ($keep -contains $top) { return }
    $dest = Join-Path $Folder $rel
    if ($rel -ieq 'launch.bat') { $dest = Join-Path $Folder 'launch.bat.new' }   # swapped in by launch.bat itself
    New-Item -ItemType Directory -Path (Split-Path $dest) -Force | Out-Null
    Copy-Item -Path $_.FullName -Destination $dest -Force
  }
  Remove-Item -Path $tmp -Recurse -Force
  Log "updated $local -> $remote"
  exit 0
} catch {
  Log ("update skipped: " + $_.Exception.Message)
  exit 1
}
